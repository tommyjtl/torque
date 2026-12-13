/* SPDX-License-Identifier: GPL-2.0-only */
#ifndef TORQUE_GT911_POLICY_H
#define TORQUE_GT911_POLICY_H
static unsigned int gt911_backoff_ms(unsigned int attempt)
{
	if (attempt >= 5)
		return 30000;
	return 1000U << attempt;
}
static unsigned int gt911_axis(unsigned int value, unsigned int maximum, int invert)
{
	return invert ? maximum - value : value;
}
#endif
