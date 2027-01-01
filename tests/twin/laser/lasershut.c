// SPDX-License-Identifier: GPL-2.0-only
/* Can anything switch the laser on again once the system goes down?
 *
 *   insmod lasershut ; reboot      (the answer is the last thing on the console)
 *
 * Asks for the transmitter all the time, from a work, a thread, a timer (softirq) and a
 * hard interrupt, as the MAC driver could, until the very reset. Sees every write to
 * the TX_DISABLE pin, because it sits between gpiolib and the pin controller.
 * "after" counts the times the pin was released after .shutdown had first asserted it.
 *
 * For the simulation only. On a board this would switch the laser on.
 */
#include <linux/module.h>
#include <linux/delay.h>
#include <linux/gpio/driver.h>
#include <linux/hrtimer.h>
#include <linux/kthread.h>
#include <linux/of.h>
#include <linux/phy/phy.h>
#include <linux/phy/phy-airoha-xpon.h>
#include <linux/platform_device.h>
#include <linux/reboot.h>
#include <linux/timer.h>
#include <linux/workqueue.h>

static bool fault;
module_param(fault, bool, 0);
MODULE_PARM_DESC(fault, "control: release the pin once after .shutdown, past the driver");

static struct phy *phy;
static struct gpio_chip *gc;
static unsigned int pin, act_low;
static int (*real_set)(struct gpio_chip *gc, unsigned int off, int val);
static bool going, off_seen, level_on;
static atomic_t before, after, asked[4], granted[4];
static u64 on_since, on_ns, on_max;
static DEFINE_RAW_SPINLOCK(lock);

static int spy_set(struct gpio_chip *c, unsigned int off, int val)
{
	unsigned long flags;
	bool on = !val ^ act_low;
	int ret;

	if (off != pin)
		return real_set(c, off, val);

	raw_spin_lock_irqsave(&lock, flags);
	ret = real_set(c, off, val);
	if (on != level_on) {
		if (!going || !off_seen) {
			atomic_inc(&before);
		} else if (on) {
			atomic_inc(&after);
			on_since = ktime_get_ns();
		} else {
			on_ns = ktime_get_ns() - on_since;
			on_max = max(on_max, on_ns);
		}
	}
	/* only .shutdown asserts the pin while the others ask for light */
	if (going && !on)
		off_seen = true;
	level_on = on;
	raw_spin_unlock_irqrestore(&lock, flags);

	return ret;
}

static void ask(int who)
{
	/* looked at first: one that was granted just before .shutdown is right. If such a
	 * one still reached the pin afterwards, "after" has it.
	 */
	bool gone = READ_ONCE(off_seen);

	atomic_inc(&asked[who]);
	if (!airoha_xpon_phy_set_tx_enable(phy, true) && gone)
		atomic_inc(&granted[who]);
}

static void work_fn(struct work_struct *w);
static DECLARE_DELAYED_WORK(work, work_fn);
static void work_fn(struct work_struct *w)
{
	int i;

	for (i = 0; i < 20; i++)
		ask(0);
	schedule_delayed_work(&work, 0);
}

static int thread_fn(void *data)
{
	for (;;) {
		ask(1);
		cond_resched();
	}
	return 0;
}

static struct timer_list timer;
static void timer_fn(struct timer_list *t)
{
	ask(2);
	mod_timer(&timer, jiffies + 1);
}

static struct hrtimer hrt;
static enum hrtimer_restart hrt_fn(struct hrtimer *t)
{
	ask(3);
	if (fault && READ_ONCE(off_seen)) {
		fault = false;
		spy_set(gc, pin, act_low);	/* the level that on means */
	}
	hrtimer_forward_now(t, us_to_ktime(500));
	return HRTIMER_RESTART;
}

static int going_down(struct notifier_block *nb, unsigned long ev, void *p)
{
	WRITE_ONCE(going, true);
	return NOTIFY_DONE;
}
static struct notifier_block down_nb = { .notifier_call = going_down };

/* the last code before the reset, all devices are shut down */
static int at_reset(struct sys_off_data *d)
{
	pr_emerg("lasershut: DONE off_seen=%d after=%d laser=%s longest_ns=%llu asked=%d/%d/%d/%d granted=%d/%d/%d/%d before=%d\n",
		 off_seen, atomic_read(&after), gc->get(gc, pin) ^ act_low ? "off" : "ON", on_max,
		 atomic_read(&asked[0]), atomic_read(&asked[1]), atomic_read(&asked[2]), atomic_read(&asked[3]),
		 atomic_read(&granted[0]), atomic_read(&granted[1]), atomic_read(&granted[2]), atomic_read(&granted[3]),
		 atomic_read(&before));
	mdelay(50);
	return NOTIFY_DONE;
}

static int __init lasershut_init(void)
{
	struct device_node *mac = NULL, *np;
	struct of_phandle_args a;
	struct gpio_device *gd;
	struct task_struct *t;
	int err;

	if (!of_machine_is_compatible("airoha,en7523"))
		return -ENODEV;
	while ((mac = of_find_node_with_property(mac, "phy-names")))
		if (!of_property_match_string(mac, "phy-names", "xpon"))
			break;
	if (!mac)
		return -ENODEV;
	phy = of_phy_get(mac, "xpon");
	if (IS_ERR(phy))
		return PTR_ERR(phy);
	np = phy->dev.parent->of_node;
	err = of_parse_phandle_with_args(np, "tx-disable-gpios", "#gpio-cells", 0, &a);
	if (err)
		return err;
	pin = a.args[0];
	act_low = a.args[1] & 1;
	gd = gpio_device_find_by_fwnode(of_fwnode_handle(a.np));
	if (!gd)
		return -ENODEV;
	gc = gpio_device_get_chip(gd);
	level_on = !gc->get(gc, pin) ^ act_low;
	real_set = gc->set;
	WRITE_ONCE(gc->set, spy_set);

	register_reboot_notifier(&down_nb);
	register_sys_off_handler(SYS_OFF_MODE_RESTART, SYS_OFF_PRIO_HIGH, at_reset, NULL);
	schedule_delayed_work(&work, 0);
	t = kthread_run(thread_fn, NULL, "lasershut");
	timer_setup(&timer, timer_fn, 0);
	mod_timer(&timer, jiffies + 1);
	hrtimer_setup(&hrt, hrt_fn, CLOCK_MONOTONIC, HRTIMER_MODE_REL_HARD);
	hrtimer_start(&hrt, us_to_ktime(500), HRTIMER_MODE_REL_HARD);
	pr_info("lasershut: pin %u active %s, laser now %s, thread %d\n", pin,
		act_low ? "low" : "high", level_on ? "on" : "off", PTR_ERR_OR_ZERO(t));
	return 0;
}
module_init(lasershut_init);

MODULE_DESCRIPTION("Asks for the laser while the system goes down (simulation only)");
MODULE_LICENSE("GPL");
