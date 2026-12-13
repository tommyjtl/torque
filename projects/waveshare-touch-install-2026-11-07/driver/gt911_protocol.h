/* SPDX-License-Identifier: GPL-2.0-only */
/* GT911 wire format derived from Linux v7.0 drivers/input/touchscreen/goodix.c. */
#ifndef TORQUE_GT911_PROTOCOL_H
#define TORQUE_GT911_PROTOCOL_H

#define TRIAL_READ_LIMIT 12
#define TRIAL_CONTACTS 5
#define TRIAL_WIDTH 480
#define TRIAL_HEIGHT 640

typedef int (*trial_read_fn)(void *ctx, unsigned short reg,
			     unsigned char *buf, int len);

/* Each callback is a register-pointer write followed by <=12 read bytes. */
static int trial_read_chunks(void *ctx, unsigned short reg,
			     unsigned char *buf, int len, trial_read_fn read)
{
	int offset = 0, size, error;

	if (!buf || len <= 0 || len > 0x10000 - (int)reg)
		return -EINVAL;
	while (offset < len) {
		size = len - offset;
		if (size > TRIAL_READ_LIMIT)
			size = TRIAL_READ_LIMIT;
		error = read(ctx, reg + offset, buf + offset, size);
		if (error)
			return error < 0 ? error : -EIO;
		offset += size;
	}
	return 0;
}

struct trial_contact {
	unsigned int id, x, y, width;
};

/* Validate the whole frame before changing any input slot. No pen/key mode. */
static int trial_decode(const unsigned char *data, int len,
			struct trial_contact *out)
{
	unsigned int seen = 0;
	int count, i;
	const unsigned char *p;

	if (!data || !out || len < 1 || !(data[0] & 0x80))
		return -EPROTO;
	count = data[0] & 0x0f;
	if (count > TRIAL_CONTACTS || len < 2 + count * 8)
		return -EPROTO;
	for (i = 0; i < count; i++) {
		p = data + 1 + i * 8;
		out[i].id = p[0] & 0x0f;
		out[i].x = p[1] | (p[2] << 8);
		out[i].y = p[3] | (p[4] << 8);
		out[i].width = p[5] | (p[6] << 8);
		if ((p[0] & 0x80) || out[i].id >= TRIAL_CONTACTS ||
		    (seen & (1U << out[i].id)) || out[i].x >= TRIAL_WIDTH ||
		    out[i].y >= TRIAL_HEIGHT)
			return -EPROTO;
		seen |= 1U << out[i].id;
	}
	return count;
}
#endif
