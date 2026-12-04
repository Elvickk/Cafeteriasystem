/*
 * Unit tests for Member 1's ordering module.
 * Run from the project root:  node --test testing/unit/order-core.test.js
 */
'use strict';

const test = require('node:test');
const assert = require('node:assert/strict');
const core = require('../../prototype/js/core.js');

const validStudent = {
  name: 'Amina Jelimo Kipchoge',
  regNo: 'CT202/128904/25',
  email: 'amina@student.must.ac.ke',
  phone: '0712 345 678',
  password: 'demo1234',
  confirmPassword: 'demo1234'
};

test('line and cart totals use integer quantities and two-decimal money', () => {
  const cart = [
    { id: 'a', price: 180, qty: 2 },
    { id: 'b', price: 70.5, qty: 1 }
  ];
  assert.equal(core.lineTotal(cart[0]), 360);
  assert.equal(core.cartSubtotal(cart), 430.5);
  assert.equal(core.cartCount(cart), 3);
  assert.equal(core.cartTotal(cart, { serviceFee: 20 }), 450.5);
});

test('cart totals ignore zero and negative quantities', () => {
  const cart = [
    { id: 'a', price: 100, qty: 0 },
    { id: 'b', price: 50, qty: -2 },
    { id: 'c', price: 30, qty: 1 }
  ];
  assert.equal(core.cartSubtotal(cart), 30);
  assert.equal(core.cartCount(cart), 1);
});

test('valid registration is accepted and normalised phone is stored', () => {
  const result = core.validateRegistration(validStudent);
  assert.equal(result.valid, true);
  assert.deepEqual(result.errors, {});
  assert.equal(core.normalisePhone('0712 345 678'), '0712345678');
});

test('registration rejects short name, bad registration number and bad email', () => {
  const result = core.validateRegistration({
    ...validStudent,
    name: 'Al',
    regNo: '12345',
    email: 'not-an-email'
  });
  assert.equal(result.valid, false);
  assert.match(result.errors.name, /full name/i);
  assert.match(result.errors.regNo, /CT202/);
  assert.match(result.errors.email, /valid email/i);
});

test('registration rejects bad Kenyan phone, short password and mismatch', () => {
  const result = core.validateRegistration({
    ...validStudent,
    phone: '0812 000 000',
    password: 'short',
    confirmPassword: 'different'
  });
  assert.equal(result.valid, false);
  assert.match(result.errors.phone, /Kenyan number/i);
  assert.match(result.errors.password, /8 characters/i);
  assert.match(result.errors.confirmPassword, /do not match/i);
});

test('login requires an identifier and a password', () => {
  assert.equal(core.validateLogin({ identifier: '', password: '' }).valid, false);
  assert.equal(core.validateLogin({ identifier: 'CT202/128904/25', password: 'demo1234' }).valid, true);
});

test('order validation rejects an empty cart, missing slot and bad method', () => {
  const result = core.validateOrder({ cart: [], pickupSlot: '', paymentMethod: 'crypto' });
  assert.equal(result.valid, false);
  assert.match(result.errors.cart, /empty/i);
  assert.match(result.errors.pickupSlot, /pickup/i);
  assert.match(result.errors.paymentMethod, /payment/i);
});

test('order validation accepts a normal cart and enforces the quantity cap', () => {
  const cart = [{ id: 'ugali-sukuma-beef', price: 180, qty: 2 }];
  assert.equal(core.validateOrder({ cart, pickupSlot: 'asap', paymentMethod: 'mpesa' }).valid, true);
  const over = core.validateOrder({ cart: [{ id: 'x', price: 10, qty: 21 }], pickupSlot: 'asap', paymentMethod: 'cash' });
  assert.equal(over.valid, false);
  assert.match(over.errors.cart, /Maximum quantity/i);
});

test('the order state machine follows the cafeteria workflow', () => {
  assert.equal(core.canTransition('Placed', 'Paid'), true);
  assert.equal(core.canTransition('Placed', 'Cancelled'), true);
  assert.equal(core.canTransition('Paid', 'Preparing'), true);
  assert.equal(core.canTransition('Preparing', 'Ready'), true);
  assert.equal(core.canTransition('Ready', 'Collected'), true);
  assert.equal(core.canTransition('Ready', 'Cancelled'), false);
  assert.equal(core.canTransition('Collected', 'Paid'), false);
  assert.equal(core.nextStatus('Placed'), 'Paid');
  assert.equal(core.nextStatus('Ready'), 'Collected');
  assert.equal(core.nextStatus('Collected'), null);
  assert.equal(core.canCancel('Placed'), true);
  assert.equal(core.canCancel('Preparing'), false);
});

test('order codes are zero-padded and date-stamped', () => {
  assert.equal(core.generateOrderCode(1, new Date('2026-11-30T08:00:00')), 'CAF-261130-001');
  assert.equal(core.generateOrderCode(42, new Date('2026-12-04T08:00:00')), 'CAF-261204-042');
});

test('pickup slots start with ASAP and use half-hour steps', () => {
  const slots = core.pickupSlots(new Date('2026-11-30T09:10:00'), 3);
  assert.equal(slots[0].value, 'asap');
  assert.equal(slots[1].label, '09:30');
  assert.equal(slots[2].label, '10:00');
  assert.equal(slots[3].label, '10:30');
});

test('preparation estimate respects the slowest item and item count', () => {
  const menu = [
    { id: 'a', prepMins: 10 },
    { id: 'b', prepMins: 18 }
  ];
  const one = core.estimatePrepMinutes([{ id: 'b', qty: 1 }], menu);
  const three = core.estimatePrepMinutes([{ id: 'b', qty: 2 }, { id: 'a', qty: 1 }], menu);
  assert.equal(one, 18);
  assert.equal(three, 22);
  assert.equal(core.estimatePrepMinutes([], menu), 0);
});
