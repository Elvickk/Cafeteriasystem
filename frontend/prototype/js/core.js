/*
 * CCS 3201 Group 3 - Campus Cafeteria Pre-order and Mobile Payment System
 * Member 1: Ordering and User Management
 *
 * core.js contains the pure, testable business rules used by the student
 * ordering interface. It has no DOM dependencies so the same functions can be
 * exercised from the browser and from Node's built-in test runner.
 */
(function (root, factory) {
  if (typeof module === 'object' && module.exports) {
    module.exports = factory();
  } else {
    root.OrderCore = factory();
  }
})(typeof self !== 'undefined' ? self : this, function () {
  'use strict';

  var ORDER_FLOW = {
    Placed: ['Paid', 'Cancelled'],
    Paid: ['Preparing', 'Cancelled'],
    Preparing: ['Ready'],
    Ready: ['Collected'],
    Collected: [],
    Cancelled: []
  };

  /* Order statuses that are still in progress (everything before a terminal state). */
  var STATUS_ACTIVE = ['Placed', 'Paid', 'Preparing', 'Ready'];

  var STATUS_META = {
    Placed: { label: 'Placed', tone: 'amber', help: 'Order received; awaiting payment confirmation.' },
    Paid: { label: 'Paid', tone: 'blue', help: 'Payment confirmed; queued for the kitchen.' },
    Preparing: { label: 'Preparing', tone: 'orange', help: 'The kitchen is preparing your meal.' },
    Ready: { label: 'Ready', tone: 'green', help: 'Ready for collection at the counter.' },
    Collected: { label: 'Collected', tone: 'slate', help: 'Order collected. Enjoy your meal!' },
    Cancelled: { label: 'Cancelled', tone: 'red', help: 'Order cancelled.' }
  };

  var PAYMENT_METHODS = [
    { id: 'mpesa', label: 'M-Pesa', hint: 'STK push to your phone', icon: 'phone' },
    { id: 'card', label: 'Card', hint: 'Visa / Mastercard', icon: 'card' },
    { id: 'cash', label: 'Cash at counter', hint: 'Pay when you collect', icon: 'cash' }
  ];

  function round2(value) {
    return Math.round((Number(value) + Number.EPSILON) * 100) / 100;
  }

  function formatKsh(value) {
    var n = Number(value) || 0;
    return 'KSh ' + n.toLocaleString('en-KE', {
      minimumFractionDigits: 0,
      maximumFractionDigits: 2
    });
  }

  function lineTotal(line) {
    var price = Number(line && line.price) || 0;
    var qty = Math.max(0, Math.floor(Number(line && line.qty) || 0));
    return round2(price * qty);
  }

  function cartSubtotal(cart) {
    if (!Array.isArray(cart)) return 0;
    return round2(cart.reduce(function (sum, line) {
      return sum + lineTotal(line);
    }, 0));
  }

  function cartCount(cart) {
    if (!Array.isArray(cart)) return 0;
    return cart.reduce(function (sum, line) {
      return sum + Math.max(0, Math.floor(Number(line.qty) || 0));
    }, 0);
  }

  function cartTotal(cart, options) {
    var opts = options || {};
    var subtotal = cartSubtotal(cart);
    var serviceFee = Number(opts.serviceFee) || 0;
    return round2(subtotal + serviceFee);
  }

  function normalisePhone(phone) {
    return String(phone || '').replace(/[\s\-()]/g, '');
  }

  function validateRegistration(data) {
    var errors = {};
    var name = String((data && data.name) || '').trim();
    var regNo = String((data && data.regNo) || '').trim().toUpperCase();
    var email = String((data && data.email) || '').trim();
    var phone = normalisePhone(data && data.phone);
    var password = String((data && data.password) || '');
    var confirm = String((data && data.confirmPassword) || '');

    if (name.length < 3) errors.name = 'Enter your full name (at least 3 characters).';
    if (!/^[A-Z]{2,4}\d{2,3}\/\d{5,7}\/\d{2}$/.test(regNo)) {
      errors.regNo = 'Use the format CT202/128904/25.';
    }
    if (!/^[^\s@]+@[^\s@]+\.[^\s@]{2,}$/.test(email)) {
      errors.email = 'Enter a valid email address.';
    }
    if (!/^(?:\+254|0)(?:7\d{8}|1\d{8})$/.test(phone)) {
      errors.phone = 'Use a Kenyan number such as 0712 345 678.';
    }
    if (password.length < 8) errors.password = 'Use at least 8 characters.';
    if (password !== confirm) errors.confirmPassword = 'Passwords do not match.';

    return { valid: Object.keys(errors).length === 0, errors: errors };
  }

  function validateLogin(data) {
    var errors = {};
    var identifier = String((data && data.identifier) || '').trim();
    var password = String((data && data.password) || '');
    if (identifier.length < 3) errors.identifier = 'Enter your registration number or email.';
    if (password.length < 1) errors.password = 'Enter your password.';
    return { valid: Object.keys(errors).length === 0, errors: errors };
  }

  function validateOrder(order) {
    var errors = {};
    var cart = (order && order.cart) || [];
    if (!Array.isArray(cart) || cart.length === 0) errors.cart = 'Your cart is empty.';
    if (Array.isArray(cart)) {
      var bad = cart.some(function (line) {
        return !line || !line.id || !(Number(line.qty) > 0) || !(Number(line.price) >= 0);
      });
      if (bad) errors.cart = 'One or more cart items are invalid.';
      var over = cart.some(function (line) { return Number(line.qty) > 20; });
      if (over) errors.cart = 'Maximum quantity per item is 20.';
    }
    if (!order || !String(order.pickupSlot || '').trim()) {
      errors.pickupSlot = 'Choose a pickup time.';
    }
    var method = String((order && order.paymentMethod) || '');
    if (!PAYMENT_METHODS.some(function (m) { return m.id === method; })) {
      errors.paymentMethod = 'Choose a payment method.';
    }
    return { valid: Object.keys(errors).length === 0, errors: errors };
  }

  function canTransition(from, to) {
    return Boolean(ORDER_FLOW[from]) && ORDER_FLOW[from].indexOf(to) !== -1;
  }

  function nextStatus(status) {
    var options = ORDER_FLOW[status] || [];
    return options.filter(function (s) { return s !== 'Cancelled'; })[0] || null;
  }

  function canCancel(status) {
    return status === 'Placed' || status === 'Paid';
  }

  /* Single source of truth for every order status change. Both the student and
   * admin views call this so timeline and payment bookkeeping cannot diverge. */
  function transitionOrder(order, nextStatus) {
    if (!order || !canTransition(order.status, nextStatus)) {
      return { ok: false, reason: 'That status change is not allowed.' };
    }
    var from = order.status;
    order.status = nextStatus;
    if (!Array.isArray(order.timeline)) order.timeline = [];
    order.timeline.push({ status: nextStatus, at: new Date().toISOString() });

    if (nextStatus === 'Paid') {
      order.paymentStatus = 'paid';
      order.paymentStatusDetail = 'Payment confirmed; queued for the kitchen.';
    } else if (nextStatus === 'Cancelled') {
      if (from === 'Paid') {
        order.paymentStatus = 'refunded';
        order.paymentStatusDetail = 'Payment refunded to the original method.';
      } else {
        order.paymentStatus = 'cancelled';
        order.paymentStatusDetail = 'Order cancelled before payment was confirmed.';
      }
    } else if (order.paymentMethod === 'cash') {
      order.paymentStatus = 'pending';
      order.paymentStatusDetail = 'Pay at the counter on collection.';
    }
    return { ok: true, order: order, from: from, status: nextStatus };
  }

  function generateOrderCode(sequence, date) {
    var d = date ? new Date(date) : new Date();
    var yy = String(d.getFullYear()).slice(-2);
    var mm = String(d.getMonth() + 1).padStart(2, '0');
    var dd = String(d.getDate()).padStart(2, '0');
    var seq = String(Math.max(1, Math.floor(sequence || 1))).padStart(3, '0');
    return 'CAF-' + yy + mm + dd + '-' + seq;
  }

  function estimatePrepMinutes(cart, lines) {
    if (!Array.isArray(cart) || cart.length === 0) return 0;
    var menu = lines || [];
    var byId = {};
    menu.forEach(function (item) { byId[item.id] = item; });
    var max = 0;
    cart.forEach(function (line) {
      var item = byId[line.id];
      var prep = item ? Number(item.prepMins) || 10 : 10;
      max = Math.max(max, prep);
    });
    var items = cartCount(cart);
    return Math.max(10, max + Math.max(0, items - 1) * 2);
  }

  function pickupSlots(now, count) {
    var n = count || 8;
    var base = now ? new Date(now) : new Date();
    var slots = [{ value: 'asap', label: 'As soon as possible', hint: 'Ready in about 20–30 minutes' }];
    var minutes = base.getMinutes();
    var next = new Date(base.getTime());
    next.setSeconds(0, 0);
    next.setMinutes(minutes <= 30 ? 30 : 0);
    if (minutes > 30) next.setHours(next.getHours() + 1);
    for (var i = 0; i < n; i++) {
      /* Closing time is 19:00 — never offer a slot at or after it. */
      if (next.getHours() >= 19) break;
      var h = next.getHours();
      var m = next.getMinutes();
      var label = String(h).padStart(2, '0') + ':' + String(m).padStart(2, '0');
      slots.push({
        value: label,
        label: label,
        hint: i === 0 ? 'Next available slot' : 'Pickup at the cafeteria counter'
      });
      next.setMinutes(next.getMinutes() + 30);
    }
    return slots;
  }

  function slug(value) {
    return String(value || '')
      .toLowerCase()
      .replace(/[^a-z0-9]+/g, '-')
      .replace(/^-+|-+$/g, '');
  }

  return {
    ORDER_FLOW: ORDER_FLOW,
    STATUS_ACTIVE: STATUS_ACTIVE,
    STATUS_META: STATUS_META,
    PAYMENT_METHODS: PAYMENT_METHODS,
    round2: round2,
    formatKsh: formatKsh,
    lineTotal: lineTotal,
    cartSubtotal: cartSubtotal,
    cartCount: cartCount,
    cartTotal: cartTotal,
    normalisePhone: normalisePhone,
    validateRegistration: validateRegistration,
    validateLogin: validateLogin,
    validateOrder: validateOrder,
    canTransition: canTransition,
    transitionOrder: transitionOrder,
    nextStatus: nextStatus,
    canCancel: canCancel,
    generateOrderCode: generateOrderCode,
    estimatePrepMinutes: estimatePrepMinutes,
    pickupSlots: pickupSlots,
    slug: slug
  };
});
