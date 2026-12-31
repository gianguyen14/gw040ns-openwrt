// SPDX-License-Identifier: GPL-2.0-or-later
/* For hil_wifi_*.py: makes the access points of mac80211_hwsim answer like mt7915e without WED
 * when the flowtable asks for a shortcut to a station: there is none. The packets of a flow then
 * leave through the bridge. hwsim itself says nothing and the flow is tied to one access point.
 */
#include <linux/module.h>
#include <linux/netdevice.h>

static struct net_device_ops ops;

static int no_path(struct net_device_path_ctx *ctx, struct net_device_path *path)
{
	return -ENODEV;
}

static int event(struct notifier_block *nb, unsigned long e, void *p)
{
	struct net_device *dev = netdev_notifier_info_to_dev(p);

	if (e != NETDEV_UP || !dev->ieee80211_ptr || dev->netdev_ops == &ops)
		return NOTIFY_DONE;
	if (!ops.ndo_open) {
		ops = *dev->netdev_ops;
		ops.ndo_fill_forward_path = no_path;
	}
	dev->netdev_ops = &ops;
	pr_info("likemt76: %s\n", dev->name);
	return NOTIFY_DONE;
}

static struct notifier_block nb = { .notifier_call = event };

static int __init start(void) { return register_netdevice_notifier(&nb); }
module_init(start);
MODULE_DESCRIPTION("hwsim answers like mt7915e without WED");
MODULE_LICENSE("GPL");
