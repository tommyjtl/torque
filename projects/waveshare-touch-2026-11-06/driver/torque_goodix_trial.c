// SPDX-License-Identifier: GPL-2.0-only
/*
 * Temporary, manually bound GT911 polling diagnostic for UNO Q CCI.
 * Based on the wire protocol and MT reporting in Linux v7.0 goodix.c:
 * Copyright (c) 2014 Red Hat Inc.
 * Copyright (c) 2015 K. Merker <merker@debian.org>
 * Based in turn on gt9xx.c by andrew@goodix.com, 2010-2012 Goodix Technology.
 *
 * This intentionally omits firmware/config upload, reset GPIOs, regulators,
 * suspend commands, pen/key reporting, OF/ACPI matches and persistent setup.
 */
#include <linux/errno.h>
#include <linux/i2c.h>
#include <linux/input.h>
#include <linux/input/mt.h>
#include <linux/jiffies.h>
#include <linux/module.h>
#include <linux/slab.h>
#include <linux/unaligned.h>
#include "gt911_protocol.h"

#define TRIAL_ID 0x8140
#define TRIAL_CONFIG 0x8047
#define TRIAL_STATUS 0x814e

struct trial_ts {
	struct i2c_client *client;
	struct input_dev *input;
	unsigned long deadline, polls, reports, errors, ack_errors;
	unsigned int consecutive_errors;
	bool halted;
};

static int trial_transfer(void *ctx, unsigned short reg, unsigned char *buf, int len)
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

/* The ONLY value write in this module: acknowledge a ready touch report. */
static int trial_ack(struct trial_ts *ts)
{
	u8 data[] = { 0x81, 0x4e, 0 };
	struct i2c_msg msg = { .addr = ts->client->addr, .len = sizeof(data), .buf = data };
	int ret = i2c_transfer(ts->client->adapter, &msg, 1);

	return ret < 0 ? ret : (ret == 1 ? 0 : -EIO);
}

static void trial_release(struct trial_ts *ts)
{
	int i;

	for (i = 0; i < TRIAL_CONTACTS; i++) {
		input_mt_slot(ts->input, i);
		input_mt_report_slot_state(ts->input, MT_TOOL_FINGER, false);
	}
	input_mt_sync_frame(ts->input);
	input_sync(ts->input);
}

static void trial_poll(struct input_dev *input)
{
	struct trial_ts *ts = input_get_drvdata(input);
	struct trial_contact contacts[TRIAL_CONTACTS];
	u8 data[2 + TRIAL_CONTACTS * 8];
	int ret, ack, count, i;

	if (ts->halted)
		return;
	/* Independent hard stop even if the operator's capture process disappears. */
	if (time_after_eq(jiffies, ts->deadline)) {
		ts->halted = true;
		trial_release(ts);
		return;
	}
	ts->polls++;
	ret = trial_read_chunks(ts->client, TRIAL_STATUS, data, 1, trial_transfer);
	if (ret)
		goto failed;
	if (!(data[0] & 0x80))
		return;
	count = data[0] & 0x0f;
	if (count > TRIAL_CONTACTS) {
		ret = -EPROTO;
		goto acknowledge;
	}
	/* The ready buffer remains owned by us until its acknowledgement. */
	ret = trial_read_chunks(ts->client, TRIAL_STATUS + 1, data + 1,
				count * 8 + 1, trial_transfer);
	if (!ret) {
		count = trial_decode(data, 2 + count * 8, contacts);
		ret = count < 0 ? count : 0;
	}
acknowledge:
	ack = trial_ack(ts);
	if (ack) {
		ts->ack_errors++;
		ret = ack;
	}
	if (ret)
		goto failed;
	for (i = 0; i < count; i++) {
		input_mt_slot(input, contacts[i].id);
		input_mt_report_slot_state(input, MT_TOOL_FINGER, true);
		input_report_abs(input, ABS_MT_POSITION_X, contacts[i].x);
		input_report_abs(input, ABS_MT_POSITION_Y, contacts[i].y);
		input_report_abs(input, ABS_MT_TOUCH_MAJOR, contacts[i].width);
	}
	input_mt_sync_frame(input);
	input_sync(input);
	ts->reports++;
	ts->consecutive_errors = 0;
	return;
failed:
	ts->errors++;
	trial_release(ts);
	if (++ts->consecutive_errors >= 5) {
		ts->halted = true;
		dev_err(&ts->client->dev, "Trial halted after five consecutive report/transport failures\n");
	}
}

static ssize_t trial_stats_show(struct device *dev, struct device_attribute *attr, char *buf)
{
	struct trial_ts *ts = i2c_get_clientdata(to_i2c_client(dev));

	return sysfs_emit(buf, "polls=%lu reports=%lu errors=%lu ack_errors=%lu halted=%u\n",
		READ_ONCE(ts->polls), READ_ONCE(ts->reports), READ_ONCE(ts->errors),
		READ_ONCE(ts->ack_errors), READ_ONCE(ts->halted));
}
static DEVICE_ATTR_RO(trial_stats);
static struct attribute *trial_attrs[] = { &dev_attr_trial_stats.attr, NULL };
ATTRIBUTE_GROUPS(trial);

static int trial_probe(struct i2c_client *client)
{
	struct trial_ts *ts;
	struct input_dev *input;
	u8 id[6], config[186];
	int error;

	if (client->addr != 0x14 || client->irq || dev_fwnode(&client->dev) ||
	    !i2c_check_functionality(client->adapter, I2C_FUNC_I2C))
		return -ENODEV;
	error = trial_read_chunks(client, TRIAL_ID, id, sizeof(id), trial_transfer);
	if (error)
		return error;
	if (memcmp(id, "911\0", 4))
		return dev_err_probe(&client->dev, -ENODEV, "Only the identified GT911 is supported\n");
	error = trial_read_chunks(client, TRIAL_CONFIG, config, sizeof(config), trial_transfer);
	if (error)
		return error;
	if (get_unaligned_le16(config + 1) != TRIAL_WIDTH ||
	    get_unaligned_le16(config + 3) != TRIAL_HEIGHT ||
	    (config[5] & 0xf) != TRIAL_CONTACTS)
		return dev_err_probe(&client->dev, -EINVAL, "Touch geometry differs from the identity probe\n");
	ts = devm_kzalloc(&client->dev, sizeof(*ts), GFP_KERNEL);
	if (!ts)
		return -ENOMEM;
	input = devm_input_allocate_device(&client->dev);
	if (!input)
		return -ENOMEM;
	ts->client = client;
	ts->input = input;
	ts->deadline = jiffies + msecs_to_jiffies(90000);
	i2c_set_clientdata(client, ts);
	input_set_drvdata(input, ts);
	input->name = "Torque GT911 trial";
	input->phys = "torque-gt911-trial/input0";
	input->id.bustype = BUS_I2C;
	input->id.product = 911;
	input->id.version = get_unaligned_le16(id + 4);
	input_set_abs_params(input, ABS_MT_POSITION_X, 0, TRIAL_WIDTH - 1, 0, 0);
	input_set_abs_params(input, ABS_MT_POSITION_Y, 0, TRIAL_HEIGHT - 1, 0, 0);
	input_set_abs_params(input, ABS_MT_TOUCH_MAJOR, 0, 65535, 0, 0);
	error = input_mt_init_slots(input, TRIAL_CONTACTS, INPUT_MT_DIRECT | INPUT_MT_DROP_UNUSED);
	if (error)
		return error;
	error = input_setup_polling(input, trial_poll);
	if (error)
		return error;
	input_set_poll_interval(input, 17);
	error = input_register_device(input);
	if (error)
		return error;
	dev_info(&client->dev, "Temporary 480x640 GT911 polling trial; hard stop in 90 seconds\n");
	return 0;
}

/* Deliberately no OF/ACPI aliases and no ordinary Goodix I2C ID. */
static const struct i2c_device_id trial_ids[] = { { "torque_gt911_trial" }, { } };
MODULE_DEVICE_TABLE(i2c, trial_ids);
static struct i2c_driver trial_driver = {
	.probe = trial_probe,
	.id_table = trial_ids,
	.driver = { .name = "torque-goodix-trial", .dev_groups = trial_groups },
};
module_i2c_driver(trial_driver);
MODULE_LICENSE("GPL");
MODULE_DESCRIPTION("Temporary GT911 CCI polling experiment; no firmware or persistent setup");
