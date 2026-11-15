import test from 'node:test';
import assert from 'node:assert/strict';
import { SUM, formErrors, isEmail, EMPTY_QUOTE, SAMPLE_RATES } from '../src/demoData.ts';

test('requires customer name, email, property size and precise scope', () => {
  const errors = formErrors(EMPTY_QUOTE);
  assert.ok(errors.some(error => error.includes('Customer name')));
  assert.ok(errors.some(error => error.includes('customer email')));
  assert.ok(errors.some(error => error.includes('Property size')));
  assert.ok(errors.some(error => error.includes('work')));
});

test('rejects invalid customer emails', () => {
  assert.equal(isEmail('invalid-address'), false);
  assert.equal(isEmail('person@example.com'), true);
});

test('sums quantities and item prices correctly', () => {
  const quote = { ...EMPTY_QUOTE, items: [
    { id: '1', description: 'Example', quantity: 100, unit: 'sq. ft.', unitPrice: 2, source: 'manual' },
    { id: '2', description: 'Cleanup', quantity: 2, unit: 'hour', unitPrice: 30, source: 'manual' },
  ] };
  assert.equal(SUM(quote), 260);
});

test('all sample services have positive demo rates', () => {
  for (const rate of Object.values(SAMPLE_RATES)) assert.ok(rate.unitPrice > 0);
});
