// SPDX-License-Identifier: GPL-2.0-only
/*
 * UNO Q GT911 CCI polling input driver, derived from the validated Torque trial.
 * Wire protocol/MT reporting based on Linux v7.0 goodix.c:
 * Copyright (c) 2014 Red Hat Inc.
 * Copyright (c) 2015 K. Merker <merker@debian.org>
 * Based on gt9xx.c by andrew@goodix.com, 2010-2012 Goodix Technology.
 * No firmware/config upload, reset GPIO, regulator or display-power commands.
 */
#include <linux/bitops.h>
#include <linux/errno.h>
#include <linux/i2c.h>
#include <linux/input.h>
#include <linux/input/mt.h>
#include <linux/jiffies.h>
#include <linux/module.h>
#include <linux/mutex.h>
#include <linux/pm.h>
#include <linux/slab.h>
#include <linux/unaligned.h>
#include "gt911_protocol.h"
#include "gt911_policy.h"

static bool invert_x = true;
static bool invert_y = true;
module_param(invert_x, bool, 0444);
module_param(invert_y, bool, 0444);
MODULE_PARM_DESC(invert_x, "Invert native X (validated landscape mapping)");
MODULE_PARM_DESC(invert_y, "Invert native Y (validated landscape mapping)");

struct gt911 {
	struct i2c_client *client;
	struct input_dev *input;
	struct mutex lock;
	unsigned long started, retry_after;
	unsigned long polls, reports, errors, ack_errors, recovery_checks, recoveries;
	unsigned long downs, ups;
	unsigned int failures, attempt;
	u8 active;
	bool degraded, wait_release, suspended, stopping, closed;
};

static int read_one(void *ctx, unsigned short reg, unsigned char *buf, int len)
{
	struct i2c_client *client = ctx;
	u8 pointer[2] = { reg >> 8, reg & 0xff };
	struct i2c_msg msgs[] = {
		{ .addr = client->addr, .len = 2, .buf = pointer },
		{ .addr = client->addr, .flags = I2C_M_RD, .len = len, .buf = buf },
	};
	int ret = i2c_transfer(client->adapter, msgs, ARRAY_SIZE(msgs));
	return ret < 0 ? ret : (ret == ARRAY_SIZE(msgs) ? 0 : -EIO);
}

/* The only value write: acknowledge a ready coordinate report. */
static int acknowledge(struct gt911 *ts)
{
	u8 data[] = { 0x81, 0x4e, 0 };
	struct i2c_msg msg = { .addr = ts->client->addr, .len = 3, .buf = data };
	int ret = i2c_transfer(ts->client->adapter, &msg, 1);
	return ret < 0 ? ret : (ret == 1 ? 0 : -EIO);
}

static int identity(struct i2c_client *client, bool full)
{
	u8 id[6], config[186];
	int error = trial_read_chunks(client, 0x8140, id, sizeof(id), read_one);
	if (error)
		return error;
	if (memcmp(id, "911\0", 4))
		return -ENODEV;
	error = trial_read_chunks(client, 0x8047, config, full ? sizeof(config) : 8, read_one);
	if (error)
		return error;
	if (get_unaligned_le16(config + 1) != 480 ||
	    get_unaligned_le16(config + 3) != 640 || (config[5] & 15) != 5)
		return -EINVAL;
	return 0;
}

static void release_all(struct gt911 *ts)
{
	int i;
	for (i = 0; i < 5; i++) {
		input_mt_slot(ts->input, i);
		input_mt_report_slot_state(ts->input, MT_TOOL_FINGER, false);
	}
	ts->ups += hweight8(ts->active);
	ts->active = 0;
	input_mt_sync_frame(ts->input);
	input_sync(ts->input);
}

static void retry_later(struct gt911 *ts)
{
	ts->degraded = true;
	ts->retry_after = jiffies + msecs_to_jiffies(gt911_backoff_ms(ts->attempt));
	if (ts->attempt < 5)
		ts->attempt++;
}

static void poll(struct input_dev *input)
{
	struct gt911 *ts = input_get_drvdata(input);
	struct trial_contact points[5];
	u8 data[42], mask = 0;
	int error, ack, count, i;

	mutex_lock(&ts->lock);
	if (ts->suspended || ts->stopping || ts->closed)
		goto out;
	if (ts->degraded) {
		if (time_before(jiffies, ts->retry_after))
			goto out;
		ts->recovery_checks++;
		error = identity(ts->client, false);
		if (error) {
			ts->errors++;
			retry_later(ts);
			goto out;
		}
		ts->degraded = false;
		ts->failures = 0;
		ts->wait_release = true;
		ts->recoveries++;
	}
	ts->polls++;
	error = trial_read_chunks(ts->client, 0x814e, data, 1, read_one);
	if (error)
		goto failed;
	if (!(data[0] & 0x80))
		goto out;
	count = data[0] & 15;
	if (count > 5) {
		error = -EPROTO;
		goto ack;
	}
	error = trial_read_chunks(ts->client, 0x814f, data + 1, count * 8 + 1, read_one);
	if (!error) {
		count = trial_decode(data, count * 8 + 2, points);
		error = count < 0 ? count : 0;
	}
ack:
	ack = acknowledge(ts);
	if (ack) {
		ts->ack_errors++;
		error = ack;
	}
	if (error)
		goto failed;
	ts->reports++;
	ts->failures = 0;
	if (ts->wait_release) {
		if (count)
			goto out;
		ts->wait_release = false;
	}
	ts->attempt = 0;
	for (i = 0; i < count; i++) {
		mask |= BIT(points[i].id);
		input_mt_slot(input, points[i].id);
		input_mt_report_slot_state(input, MT_TOOL_FINGER, true);
		input_report_abs(input, ABS_MT_POSITION_X, gt911_axis(points[i].x, 479, invert_x));
		input_report_abs(input, ABS_MT_POSITION_Y, gt911_axis(points[i].y, 639, invert_y));
		input_report_abs(input, ABS_MT_TOUCH_MAJOR, points[i].width);
	}
	ts->downs += hweight8(mask & ~ts->active);
	ts->ups += hweight8(ts->active & ~mask);
	ts->active = mask;
	input_mt_sync_frame(input);
	input_sync(input);
	goto out;
failed:
	ts->errors++;
	release_all(ts);
	ts->wait_release = true;
	if (++ts->failures >= 5)
		retry_later(ts);
out:
	mutex_unlock(&ts->lock);
}

static ssize_t stats_show(struct device *dev, struct device_attribute *attr, char *buf)
{
	struct gt911 *ts = i2c_get_clientdata(to_i2c_client(dev));
	ssize_t n;
	mutex_lock(&ts->lock);
	n = sysfs_emit(buf, "polls=%lu reports=%lu errors=%lu ack_errors=%lu downs=%lu ups=%lu active=%u degraded=%u wait_release=%u suspended=%u recovery_checks=%lu recoveries=%lu uptime_ms=%lu\n",
		ts->polls, ts->reports, ts->errors, ts->ack_errors, ts->downs, ts->ups,
		hweight8(ts->active), ts->degraded, ts->wait_release, ts->suspended,
		ts->recovery_checks, ts->recoveries, (unsigned long)jiffies_to_msecs(jiffies - ts->started));
	mutex_unlock(&ts->lock);
	return n;
}
static DEVICE_ATTR_RO(stats);
static struct attribute *gt911_attrs[] = { &dev_attr_stats.attr, NULL };
ATTRIBUTE_GROUPS(gt911);

static int open_input(struct input_dev *input)
{
	struct gt911 *ts = input_get_drvdata(input);
	mutex_lock(&ts->lock);
	ts->closed = false;
	mutex_unlock(&ts->lock);
	return 0;
}

static void close_input(struct input_dev *input)
{
	struct gt911 *ts = input_get_drvdata(input);
	mutex_lock(&ts->lock);
	ts->closed = true;
	if (ts->active) {
		release_all(ts);
		ts->wait_release = true;
	}
	mutex_unlock(&ts->lock);
}

static int probe(struct i2c_client *client)
{
	struct gt911 *ts;
	struct input_dev *input;
	int error;
	if (client->addr != 0x14 || client->irq || dev_fwnode(&client->dev) ||
	    !i2c_check_functionality(client->adapter, I2C_FUNC_I2C))
		return -ENODEV;
	error = identity(client, true);
	if (error)
		return dev_err_probe(&client->dev, error, "GT911 identity/config check failed\n");
	ts = devm_kzalloc(&client->dev, sizeof(*ts), GFP_KERNEL);
	if (!ts)
		return -ENOMEM;
	input = devm_input_allocate_device(&client->dev);
	if (!input)
		return -ENOMEM;
	ts->client = client;
	ts->input = input;
	ts->started = jiffies;
	mutex_init(&ts->lock);
	i2c_set_clientdata(client, ts);
	input_set_drvdata(input, ts);
	input->name = "Waveshare UNO Q Touch";
	input->phys = "torque-gt911/input0";
	input->id.bustype = BUS_I2C;
	input->id.product = 911;
	input_set_abs_params(input, ABS_MT_POSITION_X, 0, 479, 0, 0);
	input_set_abs_params(input, ABS_MT_POSITION_Y, 0, 639, 0, 0);
	input_set_abs_params(input, ABS_MT_TOUCH_MAJOR, 0, 65535, 0, 0);
	error = input_mt_init_slots(input, 5, INPUT_MT_DIRECT | INPUT_MT_DROP_UNUSED);
	if (error)
		return error;
	error = input_setup_polling(input, poll);
	if (error)
		return error;
	input_set_poll_interval(input, 17);
	input->open = open_input;
	input->close = close_input;
	return input_register_device(input);
}

static void remove_device(struct i2c_client *client)
{
	struct gt911 *ts = i2c_get_clientdata(client);
	mutex_lock(&ts->lock);
	ts->stopping = true;
	release_all(ts);
	mutex_unlock(&ts->lock);
}

static int suspend_device(struct device *dev)
{
	struct gt911 *ts = i2c_get_clientdata(to_i2c_client(dev));
	mutex_lock(&ts->lock);
	ts->suspended = true;
	release_all(ts);
	mutex_unlock(&ts->lock);
	return 0;
}

static int resume_device(struct device *dev)
{
	struct gt911 *ts = i2c_get_clientdata(to_i2c_client(dev));
	mutex_lock(&ts->lock);
	ts->suspended = false;
	ts->degraded = true;
	ts->wait_release = true;
	ts->retry_after = jiffies;
	mutex_unlock(&ts->lock);
	return 0;
}
static DEFINE_SIMPLE_DEV_PM_OPS(gt911_pm, suspend_device, resume_device);
static const struct i2c_device_id ids[] = { { "torque_gt911" }, { } };
MODULE_DEVICE_TABLE(i2c, ids);
static struct i2c_driver gt911_driver = {
	.probe = probe, .remove = remove_device, .id_table = ids,
	.driver = { .name = "torque-gt911", .dev_groups = gt911_groups, .pm = pm_sleep_ptr(&gt911_pm) },
};
module_i2c_driver(gt911_driver);
MODULE_LICENSE("GPL");
MODULE_VERSION("2026.11.07");
MODULE_DESCRIPTION("UNO Q GT911 chunked polling input with bounded recovery and landscape calibration");
