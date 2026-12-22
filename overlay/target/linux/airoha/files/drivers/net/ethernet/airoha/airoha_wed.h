/* SPDX-License-Identifier: GPL-2.0-only */
/*
 * EN7523 WED (Wireless Ethernet Dispatch) private interface.
 */

#ifndef __AIROHA_WED_PRIV_H
#define __AIROHA_WED_PRIV_H

#include <linux/mutex.h>
#include <linux/of.h>

struct airoha_eth;
struct mtk_wed_hw;

#if IS_ENABLED(CONFIG_NET_AIROHA_SOC_WED)
extern struct mutex airoha_wed_lock;

int airoha_wed_add_hw(struct airoha_eth *eth, struct device_node *np, int index);
void airoha_wed_exit(void);
int airoha_wed_flow_prepare(int index);
bool airoha_wed_flow_allowed(int index);
#else
static inline int airoha_wed_add_hw(struct airoha_eth *eth,
				    struct device_node *np, int index)
{
	of_node_put(np);
	return 0;
}

static inline void airoha_wed_exit(void)
{
}

static inline int airoha_wed_flow_prepare(int index)
{
	return -EOPNOTSUPP;
}

static inline bool airoha_wed_flow_allowed(int index)
{
	return false;
}
#endif

#if IS_ENABLED(CONFIG_NET_AIROHA_SOC_WED) && IS_ENABLED(CONFIG_DEBUG_FS)
void airoha_wed_hw_add_debugfs(struct mtk_wed_hw *hw);
#else
static inline void airoha_wed_hw_add_debugfs(struct mtk_wed_hw *hw)
{
}
#endif

#endif
