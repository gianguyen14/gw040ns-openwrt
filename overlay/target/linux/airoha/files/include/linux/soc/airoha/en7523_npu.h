/* SPDX-License-Identifier: GPL-2.0-only */
/*
 * EN7523 NPU: Wi-Fi receive path in front of an MT7915/MT7916.
 * The NPU owns the RX data rings of the Wi-Fi chip, puts the frames of a block
 * ack session in order and hands them to the host through two rings of its own.
 */
#ifndef __EN7523_NPU_H
#define __EN7523_NPU_H

#include <linux/err.h>
#include <linux/types.h>

struct device;
struct en7523_npu;
struct napi_struct;
struct sk_buff;

#define EN7523_NPU_BANDS	2
/* the block ack command has 8 bits for the station */
#define EN7523_NPU_MAX_WCID	256
/* room for one descriptor ring in the memory of the NPU */
#define EN7523_NPU_MAX_NDESC	1536

/* Where the two PCIe functions of the Wi-Fi chip are. The firmware opens a window
 * to the descriptor ring of each band for that port only. Values of the firmware.
 */
enum en7523_npu_port {
	EN7523_NPU_PORT0,		/* one link, both bands on port 0 */
	EN7523_NPU_PORT1,		/* one link, both bands on port 1 */
	EN7523_NPU_PORT0_PORT1,		/* band 0 on port 0, band 1 on port 1 */
	EN7523_NPU_PORT1_PORT0,		/* band 0 on port 1, band 1 on port 0 */
};

struct en7523_npu_ops {
	/* NAPI context. skb starts with the RX descriptor of the Wi-Fi chip.
	 * info is word 1 of the NPU host RX descriptor (FOE hash[14:0], CRSN[19:15]).
	 */
	void (*rx)(void *priv, int band, struct sk_buff *skb, u32 info);
	/* NAPI context, once per poll */
	void (*rx_done)(void *priv, int band, struct napi_struct *napi);
	/* Any context. The NPU no longer answers. The Wi-Fi driver must take its
	 * rings back (reset the DMA, call en7523_npu_stop()).
	 */
	void (*dead)(void *priv);
};

/* airoha_eth: TX ring 6 and TX IRQ queue 1 of QDMA0 are the NPU's from now on */
int airoha_eth_en7523_npu_claim(void);

#if IS_ENABLED(CONFIG_NET_AIROHA_EN7523_NPU)
struct en7523_npu *en7523_npu_start(struct device *dev,
				    enum en7523_npu_port port,
				    const struct en7523_npu_ops *ops, void *priv);
int en7523_npu_rx_ring(struct en7523_npu *npu, int band, phys_addr_t ring_reg,
		       u32 ndesc, u32 *desc_base);
int en7523_npu_rx_enable(struct en7523_npu *npu);
int en7523_npu_sta_flush(struct en7523_npu *npu, int band, u16 wcid);
int en7523_npu_rx_ba(struct en7523_npu *npu, int band, u16 wcid, u8 tid,
		     u16 ssn, u16 size);
void en7523_npu_rx_bar(struct en7523_npu *npu, int band, u16 wcid, u8 tid,
		       u16 ssn);
void en7523_npu_stop(struct en7523_npu *npu);
int en7523_npu_set_force_to_cpu(bool force);
bool en7523_npu_force_to_cpu(void);
#else
static inline struct en7523_npu *
en7523_npu_start(struct device *dev, enum en7523_npu_port port,
		 const struct en7523_npu_ops *ops, void *priv)
{
	return ERR_PTR(-ENODEV);
}

static inline int en7523_npu_rx_ring(struct en7523_npu *npu, int band,
				     phys_addr_t ring_reg, u32 ndesc,
				     u32 *desc_base)
{
	return -ENODEV;
}

static inline int en7523_npu_rx_enable(struct en7523_npu *npu)
{
	return -ENODEV;
}

static inline int en7523_npu_sta_flush(struct en7523_npu *npu, int band, u16 wcid)
{
	return -ENODEV;
}

static inline int en7523_npu_rx_ba(struct en7523_npu *npu, int band, u16 wcid,
				   u8 tid, u16 ssn, u16 size)
{
	return -ENODEV;
}

static inline void en7523_npu_rx_bar(struct en7523_npu *npu, int band, u16 wcid,
				     u8 tid, u16 ssn)
{
}

static inline void en7523_npu_stop(struct en7523_npu *npu)
{
}

static inline int en7523_npu_set_force_to_cpu(bool force)
{
	return force ? 0 : -ENODEV;
}

static inline bool en7523_npu_force_to_cpu(void)
{
	return true;
}
#endif

#endif /* __EN7523_NPU_H */
