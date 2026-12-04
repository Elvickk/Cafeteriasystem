/*
 * CCS 3201 Group 3 — Campus Cafeteria Pre-order and Mobile Payment System
 * Member 1: Ordering and User Management
 *
 * app.js — student-facing ordering interface.
 * Data is persisted in localStorage so the prototype runs from a single
 * folder without a server. The payment facade is deliberately isolated so
 * Member 2 can replace the mock gateways with the real M-Pesa integration.
 */
(function () {
  'use strict';

  var C = window.OrderCore;
  var DATA = window.CafeteriaData;
  var STORE = {
    users: 'mustCafeteria.users.v2',
    session: 'mustCafeteria.session.v2',
    orders: 'mustCafeteria.orders.v2',
    cart: 'mustCafeteria.cart.v2.',
    menu: 'mustCafeteria.menu.v2'
  };

  var state = {
    users: [],
    user: null,
    orders: [],
    cart: [],
    category: 'all',
    search: '',
    orderFilter: 'all',
    route: 'dashboard',
    checkout: null,
    adminRoute: 'overview',
    adminOrderFilter: 'all',
    adminSearch: '',
    adminEditId: null,
    paymentPending: false,
    adminUser: null,
    adminPreview: false
  };

  /* Deletions are tracked so a save from another tab cannot resurrect a record
   * that was removed here between the last read and the next write. */
  var tombstones = { users: {}, menu: {}, orders: {} };
  var isSyncing = false;

  /* ------------------------------- Utilities ------------------------------ */
  function $(selector, root) { return (root || document).querySelector(selector); }
  function $$(selector, root) { return Array.prototype.slice.call((root || document).querySelectorAll(selector)); }
  function esc(value) {
    return String(value == null ? '' : value)
      .replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;').replace(/'/g, '&#39;');
  }
  /* Admin-editable tones are interpolated into class attributes — strip
   * anything that could escape the class or introduce markup. */
  function toneClass(value) {
    var safe = String(value || 'forest').replace(/[^a-z0-9_-]/gi, '');
    return 'tone-' + esc(safe || 'forest');
  }
  function icon(name, cls) {
    return '<svg class="icon ' + esc(cls || '') + '" aria-hidden="true"><use href="#i-' + esc(name) + '"></use></svg>';
  }
  function read(key, fallback) {
    try {
      var raw = localStorage.getItem(key);
      return raw ? JSON.parse(raw) : fallback;
    } catch (err) { return fallback; }
  }
  function write(key, value) {
    try { localStorage.setItem(key, JSON.stringify(value)); } catch (err) { /* storage may be full */ }
  }
  function remove(key) { try { localStorage.removeItem(key); } catch (err) { /* ignore */ } }
  function markDeleted(key, id) { tombstones[key][String(id)] = true; }
  /* Re-read before every write: merge this tab's records over the latest stored
   * copy so an unrelated change in another tab is not silently lost. */
  function mergeRecords(key, records, fallback) {
    var stored = read(key, fallback);
    if (!Array.isArray(stored)) stored = Array.isArray(fallback) ? fallback : [];
    var localIds = {};
    records.forEach(function (rec) { if (rec && rec.id != null) localIds[String(rec.id)] = true; });
    var kept = stored.filter(function (rec) {
      return rec && rec.id != null && !localIds[String(rec.id)] && !tombstones[key][String(rec.id)];
    });
    return kept.concat(records);
  }
  function focusMain(selector) {
    var el = $(selector);
    if (!el || typeof el.focus !== 'function') return;
    try { el.focus({ preventScroll: true }); } catch (err) { el.focus(); }
  }
  function uid(prefix) {
    return prefix + '_' + Date.now().toString(36) + Math.random().toString(36).slice(2, 7);
  }
  /* Demo-only password digest. Production must use Argon2id/bcrypt over TLS. */
  function digest(text) {
    var h = 2166136261;
    var s = 'must-cafeteria:' + String(text);
    for (var i = 0; i < s.length; i++) {
      h ^= s.charCodeAt(i);
      h = Math.imul(h, 16777619);
    }
    return ('00000000' + (h >>> 0).toString(16)).slice(-8);
  }
  function initials(name) {
    return String(name || 'Student').split(/\s+/).filter(Boolean).slice(0, 2)
      .map(function (p) { return p.charAt(0).toUpperCase(); }).join('');
  }
  function fmtTime(iso) {
    return new Date(iso).toLocaleTimeString('en-KE', { hour: '2-digit', minute: '2-digit' });
  }
  function fmtDate(iso) {
    return new Date(iso).toLocaleDateString('en-KE', { day: 'numeric', month: 'short', year: 'numeric' });
  }
  function fmtDateTime(iso) { return fmtDate(iso) + ' · ' + fmtTime(iso); }
  function timeAgo(iso) {
    var mins = Math.max(0, Math.round((Date.now() - new Date(iso).getTime()) / 60000));
    if (mins < 1) return 'just now';
    if (mins < 60) return mins + ' min ago';
    var hrs = Math.round(mins / 60);
    if (hrs < 24) return hrs + ' hr' + (hrs === 1 ? '' : 's') + ' ago';
    var days = Math.round(hrs / 24);
    if (days === 1) return 'yesterday';
    if (days < 7) return days + ' days ago';
    return fmtDate(iso);
  }
  function greeting() {
    var h = new Date().getHours();
    if (h < 12) return 'Good morning';
    if (h < 17) return 'Good afternoon';
    return 'Good evening';
  }
  function statusChip(status) {
    var meta = C.STATUS_META[status] || C.STATUS_META.Placed;
    return '<span class="status-chip status-' + meta.tone + '">' + esc(meta.label) + '</span>';
  }
  function menuById(id) {
    return state.menu.filter(function (m) { return m.id === id; })[0];
  }
  function cartQty(id) {
    var line = state.cart.filter(function (l) { return l.id === id; })[0];
    return line ? line.qty : 0;
  }
  function activeOrders() {
    return state.orders.filter(function (o) { return C.STATUS_ACTIVE.indexOf(o.status) !== -1; });
  }
  function toast(message, type) {
    var root = $('#toastRoot');
    if (!root) return;
    var el = document.createElement('div');
    el.className = 'toast toast-' + (type || 'success');
    el.innerHTML = icon(type === 'error' ? 'info' : type === 'info' ? 'info' : 'check') + '<span>' + esc(message) + '</span>';
    root.appendChild(el);
    setTimeout(function () {
      el.style.opacity = '0';
      el.style.transform = 'translateY(6px)';
      el.style.transition = 'opacity .2s, transform .2s';
      setTimeout(function () { el.remove(); }, 220);
    }, 3200);
  }

  function clearToasts() {
    var root = $('#toastRoot');
    if (root) root.innerHTML = '';
  }

  /* Menu is loaded from storage in seed() so admin edits survive reloads. */

  /* ------------------------------- Seed data ------------------------------ */
  /* Discard data written by the previous demo identity (v1 keys). This is a
   * prototype-only migration: it ensures the fresh demo student is always
   * shown even if an older build has already seeded this browser. */
  function clearLegacyStorage() {
    try {
      Object.keys(localStorage).forEach(function (key) {
        if (key.indexOf('mustCafeteria.') === 0 && key.indexOf('.v1') !== -1) {
          localStorage.removeItem(key);
        }
      });
    } catch (err) { /* storage may be unavailable */ }
  }

  function seed() {
    clearLegacyStorage();
    state.users = read(STORE.users, []);
    state.orders = read(STORE.orders, []);
    var savedMenu = read(STORE.menu, null);
    if (Array.isArray(savedMenu) && savedMenu.length) {
      state.menu = savedMenu;
    } else {
      state.menu = DATA.menu.map(function (m) { return Object.assign({}, m); });
      write(STORE.menu, state.menu);
    }
    if (state.users.length) {
      /* Older v2 datasets predate the admin role — add it without losing data. */
      if (!state.users.some(function (u) { return u.id === 'usr_admin'; })) {
        state.users.push({
          id: 'usr_admin',
          name: 'Catering Manager',
          regNo: 'ADMIN/2026',
          email: 'admin@must.ac.ke',
          phone: '0722000000',
          passwordHash: digest('admin1234'),
          role: 'admin',
          createdAt: new Date(Date.now() - 30 * 86400000).toISOString()
        });
        write(STORE.users, state.users);
      }
      return;
    }

    var demo = {
      id: 'usr_demo',
      name: 'Amina Jelimo Kipchoge',
      regNo: 'CT202/128904/25',
      email: 'amina@student.must.ac.ke',
      phone: '0712345678',
      passwordHash: digest('demo1234'),
      createdAt: new Date(Date.now() - 20 * 86400000).toISOString()
    };
    var admin = {
      id: 'usr_admin',
      name: 'Catering Manager',
      regNo: 'ADMIN/2026',
      email: 'admin@must.ac.ke',
      phone: '0722000000',
      passwordHash: digest('admin1234'),
      role: 'admin',
      createdAt: new Date(Date.now() - 30 * 86400000).toISOString()
    };
    state.users = [demo, admin];

    var now = new Date();
    var yesterday = new Date(now.getTime() - 26 * 3600000);
    var today = new Date(now.getTime() - 95 * 60000);
    var seedOrders = [
      {
        id: 'ord_seed_2',
        code: C.generateOrderCode(2, today),
        studentId: demo.id,
        items: [
          { id: 'ugali-sukuma-beef', name: 'Ugali, Sukuma & Beef', price: 180, qty: 1, emoji: '🍲', tone: 'forest' },
          { id: 'passion-juice', name: 'Fresh Passion Juice', price: 70, qty: 1, emoji: '🧃', tone: 'sunrise' }
        ],
        subtotal: 250, total: 250,
        pickupSlot: '13:00', pickupLabel: '13:00',
        paymentMethod: 'mpesa', paymentStatus: 'paid', paymentRef: 'MP' + (today.getTime() + '').slice(-8),
        status: 'Preparing',
        createdAt: today.toISOString(),
        timeline: [
          { status: 'Placed', at: today.toISOString() },
          { status: 'Paid', at: new Date(today.getTime() + 45000).toISOString() },
          { status: 'Preparing', at: new Date(today.getTime() + 180000).toISOString() }
        ]
      },
      {
        id: 'ord_seed_1',
        code: C.generateOrderCode(1, yesterday),
        studentId: demo.id,
        items: [
          { id: 'rice-chicken', name: 'Rice & Chicken Stew', price: 220, qty: 1, emoji: '🍛', tone: 'sunset' },
          { id: 'water', name: 'Bottled Water 500 ml', price: 50, qty: 2, emoji: '💧', tone: 'ocean' }
        ],
        subtotal: 320, total: 320,
        pickupSlot: '12:30', pickupLabel: '12:30',
        paymentMethod: 'mpesa', paymentStatus: 'paid', paymentRef: 'MP' + (yesterday.getTime() + '').slice(-8),
        status: 'Collected',
        createdAt: yesterday.toISOString(),
        timeline: [
          { status: 'Placed', at: yesterday.toISOString() },
          { status: 'Paid', at: new Date(yesterday.getTime() + 30000).toISOString() },
          { status: 'Preparing', at: new Date(yesterday.getTime() + 120000).toISOString() },
          { status: 'Ready', at: new Date(yesterday.getTime() + 900000).toISOString() },
          { status: 'Collected', at: new Date(yesterday.getTime() + 1080000).toISOString() }
        ]
      }
    ];
    state.orders = seedOrders;
    write(STORE.users, state.users);
    write(STORE.orders, state.orders);
  }

  /* --------------------------------- Auth --------------------------------- */
  function showAuth() {
    $('#appView').classList.add('is-hidden');
    $('#adminView').classList.add('is-hidden');
    $('#authView').classList.remove('is-hidden');
    $('#bootScreen').classList.add('is-done');
    var back = $('#backToAdmin');
    if (back) back.classList.add('is-hidden');
    switchAuthTab('login');
  }

  function switchAuthTab(tab) {
    var login = tab === 'login';
    $('#tabLogin').classList.toggle('is-active', login);
    $('#tabRegister').classList.toggle('is-active', !login);
    $('#tabLogin').setAttribute('aria-selected', String(login));
    $('#tabRegister').setAttribute('aria-selected', String(!login));
    $('#loginForm').classList.toggle('is-hidden', !login);
    $('#registerForm').classList.toggle('is-hidden', login);
    $('#authTitle').textContent = login ? 'Welcome back' : 'Join the table';
    $('#authSubtitle').textContent = login ? 'Sign in to order from today’s menu.' : 'Create your student account in under a minute.';
    clearFieldErrors(login ? '#loginForm' : '#registerForm');
  }

  function clearFieldErrors(formSelector) {
    $$(formSelector + ' .field-error').forEach(function (el) {
      el.textContent = '';
      el.classList.remove('is-visible');
    });
    $$(formSelector + ' input').forEach(function (el) { el.classList.remove('is-invalid'); });
  }

  function showFieldErrors(formSelector, errors) {
    Object.keys(errors).forEach(function (key) {
      var el = $(formSelector + ' [data-error-for="' + key + '"]');
      if (el) { el.textContent = errors[key]; el.classList.add('is-visible'); }
      var input = $(formSelector + ' [name="' + key + '"]');
      if (input) input.classList.add('is-invalid');
    });
  }

  function login(identifier, password) {
    var id = String(identifier || '').trim().toLowerCase();
    var user = state.users.filter(function (u) {
      return u.regNo.toLowerCase() === id || u.email.toLowerCase() === id;
    })[0];
    if (!user || user.passwordHash !== digest(password)) {
      return { ok: false, errors: { identifier: 'No account matches those details.', password: 'Check your password and try again.' } };
    }
    return { ok: true, user: user };
  }

  function clearPreview() {
    state.adminPreview = false;
    state.adminUser = null;
    var back = $('#backToAdmin');
    if (back) back.classList.add('is-hidden');
  }

  function enterApp(user) {
    state.user = user;
    if (user.role === 'admin') { enterAdmin(user); return; }
    state.cart = read(STORE.cart + user.id, []);
    state.orders = read(STORE.orders, []).filter(function (o) { return o.studentId === user.id; });
    write(STORE.session, { userId: user.id });
    $('#authView').classList.add('is-hidden');
    $('#adminView').classList.add('is-hidden');
    $('#appView').classList.remove('is-hidden');
    $('#bootScreen').classList.add('is-done');
    updateShell();
    var hash = location.hash.replace(/^#\/?/, '');
    if (!hash || hash === 'login' || hash.indexOf('admin') === 0) hash = 'dashboard';
    navigate(hash);
  }

  function logout() {
    remove(STORE.session);
    state.user = null;
    state.cart = [];
    state.orders = [];
    state.search = '';
    state.category = 'all';
    state.orderFilter = 'all';
    state.adminSearch = '';
    state.adminOrderFilter = 'all';
    state.checkout = null;
    state.paymentPending = false;
    clearPreview();
    var globalSearch = $('#globalSearch');
    var adminSearch = $('#adminSearch');
    if (globalSearch) globalSearch.value = '';
    if (adminSearch) adminSearch.value = '';
    location.hash = '#/login';
    showAuth();
    toast('You have signed out.', 'info');
  }

  function updateShell() {
    if (!state.user) return;
    var name = state.user.name;
    $('#sideName').textContent = name;
    $('#sideReg').textContent = state.user.regNo;
    $('#sideAvatar').textContent = initials(name);
    $('#userMenuBtn').textContent = initials(name);
    var back = $('#backToAdmin');
    if (back) back.classList.toggle('is-hidden', !state.adminPreview);
  }

  /* -------------------------------- Routing ------------------------------- */
  function navigate(route) {
    route = String(route || 'dashboard');
    if (route.split('/')[0] === 'admin' && (!state.user || !isAdmin(state.user))) route = 'dashboard';
    state.route = route.split('/')[0] || 'dashboard';
    location.hash = '#/' + route;
    renderPage();
    updateNav();
    focusMain('#pageContent');
  }

  function updateNav() {
    $$('[data-nav]').forEach(function (el) {
      el.classList.toggle('is-active', el.getAttribute('data-nav') === state.route);
    });
  }

  function updateAdminNav() {
    $$('[data-admin-nav]').forEach(function (el) {
      el.classList.toggle('is-active', el.getAttribute('data-admin-nav') === state.adminRoute);
    });
  }

  /* -------------------------- Admin console ------------------------------- */
  /* Role-based catering-manager view. It reads and writes the same localStorage
   * "database" as the student app, so edits are visible on the next load. */
  function saveUsers() { write(STORE.users, mergeRecords(STORE.users, state.users, [])); }
  function saveMenu() { write(STORE.menu, mergeRecords(STORE.menu, state.menu, [])); }
  function saveAdminOrders() { write(STORE.orders, mergeRecords(STORE.orders, state.orders, [])); }
  function isAdmin(u) { return Boolean(u && u.role === 'admin'); }
  function userById(id) {
    return state.users.filter(function (u) { return u.id === id; })[0];
  }
  function ordersForUser(id) {
    return state.orders.filter(function (o) { return o.studentId === id; });
  }
  function studentName(id) {
    var u = userById(id);
    return u ? u.name : 'Unknown student';
  }

  function enterAdmin(user) {
    state.user = user;
    state.orders = read(STORE.orders, []);
    state.adminSearch = '';
    state.adminOrderFilter = 'all';
    state.adminPreview = false;
    var adminSearch = $('#adminSearch');
    if (adminSearch) adminSearch.value = '';
    write(STORE.session, { userId: user.id });
    $('#appView').classList.add('is-hidden');
    $('#authView').classList.add('is-hidden');
    $('#adminView').classList.remove('is-hidden');
    $('#bootScreen').classList.add('is-done');
    $('#adminName').textContent = user.name;
    $('#adminRole').textContent = 'Catering manager · Administrator';
    $('#adminAvatar').textContent = initials(user.name);
    navigateAdmin(state.adminRoute || 'overview');
  }

  function navigateAdmin(route) {
    state.adminRoute = route;
    location.hash = '#/admin/' + route;
    renderAdminPage();
    updateAdminNav();
    focusMain('#adminContent');
  }

  function renderAdminPage() {
    if (!state.user || !isAdmin(state.user)) { showAuth(); return; }
    var root = $('#adminContent');
    if (!root) return;
    if (state.adminRoute === 'users') renderAdminUsers(root);
    else if (state.adminRoute === 'menu') renderAdminMenu(root);
    else if (state.adminRoute === 'orders') renderAdminOrders(root);
    else renderAdminOverview(root);
    root.scrollTop = 0;
  }

  function adminStat(iconName, label, value, hint) {
    return '<div class="admin-stat"><span class="admin-stat-icon">' + icon(iconName) + '</span>' +
      '<div><small>' + label + '</small><strong>' + esc(value) + '</strong><em>' + esc(hint) + '</em></div></div>';
  }

  function adminTable(headers, rows, caption) {
    return '<div class="admin-table-wrap"><table class="admin-table">' +
      '<caption class="sr-only">' + esc(caption || 'Database records') + '</caption><thead><tr>' +
      headers.map(function (h) { return '<th>' + esc(h) + '</th>'; }).join('') +
      '</tr></thead><tbody>' + (rows.length ? rows.join('') :
        '<tr><td colspan="' + headers.length + '" class="admin-empty">No matching records.</td></tr>') +
      '</tbody></table></div>';
  }

  function adminActions(buttons) { return '<div class="admin-actions">' + buttons.join('') + '</div>'; }
  function adminBtn(attr, label, cls) {
    return '<button class="admin-mini ' + esc(cls || '') + '" ' + attr + '>' + esc(label) + '</button>';
  }

  function renderAdminOverview(root) {
    var students = state.users.filter(function (u) { return !isAdmin(u); });
    var active = state.orders.filter(function (o) { return C.STATUS_ACTIVE.indexOf(o.status) !== -1; }).length;
    var revenue = state.orders.reduce(function (s, o) {
      return o.status === 'Cancelled' ? s : s + (Number(o.total) || 0);
    }, 0);
    var recent = state.orders.slice().sort(function (a, b) {
      return new Date(b.createdAt).getTime() - new Date(a.createdAt).getTime();
    }).slice(0, 6);
    var rows = recent.map(function (o) {
      return '<tr><td><strong>' + esc(o.code) + '</strong></td><td>' + esc(studentName(o.studentId)) +
        '</td><td>' + C.formatKsh(o.total) + '</td><td>' + statusChip(o.status) + '</td><td>' +
        esc(fmtDateTime(o.createdAt)) + '</td></tr>';
    });
    root.innerHTML =
      '<div class="page-head"><div><span class="eyebrow">Catering manager console</span>' +
        '<h1>Database overview</h1><p>Live view of the records stored in this browser.</p></div>' +
        '<span class="summary-pill">Administrator access</span></div>' +
      '<div class="admin-stat-grid">' +
        adminStat('user', 'Registered students', students.length, 'Excludes admin account') +
        adminStat('bowl', 'Menu items', state.menu.length,
          state.menu.filter(function (m) { return m.available; }).length + ' available') +
        adminStat('receipt', 'Total orders', state.orders.length, active + ' currently active') +
        adminStat('cash', 'Order value', C.formatKsh(revenue), 'Excludes cancelled') +
      '</div>' +
      '<div class="section-head"><div><h2>Recent orders</h2><p>Most recent six records in the database.</p></div>' +
        '<a class="text-link" href="#/admin/orders">All orders ' + icon('arrow') + '</a></div>' +
      adminTable(['Order code', 'Student', 'Total', 'Status', 'Placed'], rows, 'Six most recent orders') +
      '<div class="section-head"><div><h2>Database controls</h2><p>Export a snapshot or reset the prototype data.</p></div></div>' +
      '<div class="admin-panel">' +
        '<p class="helper">Storage keys: <code>' + esc(STORE.users) + '</code>, <code>' + esc(STORE.menu) +
        '</code>, <code>' + esc(STORE.orders) + '</code>, <code>' + esc(STORE.session) + '</code>.</p>' +
        adminActions([
          adminBtn('id="adminExport"', 'Export JSON', 'admin-mini-primary'),
          adminBtn('id="adminReset"', 'Reset all data', 'admin-mini-danger')
        ]) +
      '</div>';
  }

  function matchesAdminSearch(value) {
    if (!state.adminSearch) return true;
    return String(value || '').toLowerCase().indexOf(state.adminSearch.toLowerCase()) !== -1;
  }

  function renderAdminUsers(root) {
    var users = state.users.filter(function (u) {
      return matchesAdminSearch(u.name) || matchesAdminSearch(u.regNo) || matchesAdminSearch(u.email);
    });
    var rows = users.map(function (u) {
      var roleChip = isAdmin(u) ? '<span class="role-chip role-admin">Admin</span>' :
        '<span class="role-chip">Student</span>';
      return '<tr><td><strong>' + esc(u.name) + '</strong></td><td>' + esc(u.regNo) + '</td><td>' +
        esc(u.email) + '</td><td>' + esc(u.phone) + '</td><td>' + roleChip + '</td><td>' +
        ordersForUser(u.id).length + '</td><td>' + esc(fmtDate(u.createdAt)) + '</td><td>' +
        adminActions([
          adminBtn('data-admin-edit-user="' + esc(u.id) + '"', 'Edit'),
          isAdmin(u) ? '' : adminBtn('data-admin-delete-user="' + esc(u.id) + '"', 'Delete', 'admin-mini-danger')
        ]) + '</td></tr>';
    });
    root.innerHTML =
      '<div class="page-head"><div><span class="eyebrow">Database · users</span><h1>Registered users</h1>' +
        '<p>' + state.users.length + ' accounts, including the catering manager.</p></div>' +
        adminBtn('data-admin-add-user', '+ Add user', 'admin-mini-primary') + '</div>' +
      adminTable(['Name', 'Registration no.', 'Email', 'Phone', 'Role', 'Orders', 'Joined', 'Actions'], rows,
        'Registered user accounts');
  }

  function renderAdminMenu(root) {
    var items = state.menu.filter(function (m) {
      return matchesAdminSearch(m.name) || matchesAdminSearch(m.category) || matchesAdminSearch(m.id);
    });
    var rows = items.map(function (m) {
      var avail = m.available ? '<span class="role-chip role-yes">Available</span>' :
        '<span class="role-chip role-no">Sold out</span>';
      return '<tr><td><span class="admin-emoji">' + esc(m.emoji || '🍽️') + '</span></td><td><strong>' +
        esc(m.name) + '</strong><small>' + esc(m.id) + '</small></td><td>' + esc(m.category) + '</td><td>' +
        C.formatKsh(m.price) + '</td><td>' + esc(m.prepMins) + ' min</td><td>' + avail + '</td><td>' +
        adminActions([
          adminBtn('data-admin-toggle-meal="' + esc(m.id) + '"', m.available ? 'Mark sold out' : 'Make available'),
          adminBtn('data-admin-edit-meal="' + esc(m.id) + '"', 'Edit'),
          adminBtn('data-admin-delete-meal="' + esc(m.id) + '"', 'Delete', 'admin-mini-danger')
        ]) + '</td></tr>';
    });
    root.innerHTML =
      '<div class="page-head"><div><span class="eyebrow">Database · menu</span><h1>Menu catalogue</h1>' +
        '<p>' + state.menu.length + ' items. Edits appear in the student menu on reload.</p></div>' +
        adminBtn('data-admin-add-meal', '+ Add meal', 'admin-mini-primary') + '</div>' +
      adminTable(['', 'Meal', 'Category', 'Price', 'Prep', 'Status', 'Actions'], rows, 'Menu catalogue records');
  }

  function renderAdminOrders(root) {
    var orders = state.orders.filter(function (o) {
      if (state.adminOrderFilter === 'active') return C.STATUS_ACTIVE.indexOf(o.status) !== -1;
      if (state.adminOrderFilter === 'completed') return o.status === 'Collected';
      if (state.adminOrderFilter === 'cancelled') return o.status === 'Cancelled';
      return true;
    }).filter(function (o) {
      return matchesAdminSearch(o.code) || matchesAdminSearch(studentName(o.studentId)) ||
        (o.items || []).some(function (i) { return matchesAdminSearch(i && i.name); });
    });
    var filters = [
      ['all', 'All orders'], ['active', 'Active'], ['completed', 'Completed'], ['cancelled', 'Cancelled']
    ];
    var rows = orders.map(function (o) {
      var canAdvance = Boolean(C.nextStatus(o.status));
      var buttons = [];
      if (canAdvance) buttons.push(adminBtn('data-admin-advance="' + esc(o.id) + '"',
        'Mark ' + C.STATUS_META[C.nextStatus(o.status)].label, 'admin-mini-primary'));
      if (C.canCancel(o.status)) buttons.push(adminBtn('data-admin-cancel-order="' + esc(o.id) + '"', 'Cancel'));
      buttons.push(adminBtn('data-admin-delete-order="' + esc(o.id) + '"', 'Delete', 'admin-mini-danger'));
      return '<tr><td><strong>' + esc(o.code) + '</strong></td><td>' + esc(studentName(o.studentId)) +
        '</td><td>' + (o.items || []).map(function (i) { return esc(i.qty) + '× ' + esc(i.name); }).join(', ') +
        '</td><td>' + C.formatKsh(o.total) + '</td><td>' + statusChip(o.status) + '</td><td>' +
        esc(o.paymentMethod) + '</td><td>' + adminActions(buttons) + '</td></tr>';
    });
    root.innerHTML =
      '<div class="page-head"><div><span class="eyebrow">Database · orders</span><h1>All orders</h1>' +
        '<p>' + state.orders.length + ' orders across all students.</p></div></div>' +
      '<div class="orders-toolbar"><div class="chip-row">' + filters.map(function (f) {
        return '<button class="chip ' + (state.adminOrderFilter === f[0] ? 'is-active' : '') +
          '" data-admin-filter="' + f[0] + '">' + f[1] + '</button>';
      }).join('') + '</div></div>' +
      adminTable(['Code', 'Student', 'Items', 'Total', 'Status', 'Payment', 'Actions'], rows, 'All placed orders');
  }

  function adminField(name, label, type, value, placeholder) {
    return '<label class="field"><span>' + esc(label) + '</span><input type="' + esc(type) +
      '" name="' + esc(name) + '" value="' + esc(value || '') + '" placeholder="' + esc(placeholder || '') +
      '"' + (type === 'password' ? ' autocomplete="new-password"' : '') + '></label>';
  }

  function adminUserModal(id) {
    var u = id ? userById(id) : null;
    if (!u && id) return;
    state.adminEditId = id || null;
    var f = u || { name: '', regNo: '', email: '', phone: '', role: 'student' };
    openModal(
      '<div class="modal-head"><div><span class="eyebrow">Database · users</span><h2>' +
        (u ? 'Edit user' : 'Add user') + '</h2><p>Changes are written to the prototype database.</p></div>' +
        '<button class="icon-btn" data-close-modal>' + icon('close') + '</button></div>' +
      '<form id="adminUserForm"><div class="modal-body"><div class="form-grid">' +
        adminField('name', 'Full name', 'text', f.name, 'e.g. Amina Jelimo Kipchoge') +
        adminField('regNo', 'Registration number', 'text', f.regNo, 'CT202/128904/25') +
        adminField('email', 'Email address', 'email', f.email, 'student@must.ac.ke') +
        adminField('phone', 'Phone number', 'tel', f.phone, '0712345678') +
        '<label class="field"><span>Role</span><select name="role" class="admin-select">' +
          '<option value="student"' + (f.role !== 'admin' ? ' selected' : '') + '>Student</option>' +
          '<option value="admin"' + (f.role === 'admin' ? ' selected' : '') + '>Catering manager (admin)</option>' +
        '</select></label>' +
        (u ? '' : adminField('password', 'Password (min 8 characters)', 'password', '', 'demo1234')) +
      '</div></div><div class="modal-foot">' +
        '<button type="button" class="btn btn-ghost" data-close-modal>Cancel</button>' +
        '<button type="submit" class="btn btn-primary">Save user</button></div></form>', 'modal-lg');
  }

  function adminMealModal(id) {
    var m = id ? state.menu.filter(function (x) { return x.id === id; })[0] : null;
    if (!m && id) return;
    state.adminEditId = id || null;
    var f = m || { name: '', id: '', category: 'lunch', price: '', prepMins: 10,
      emoji: '🍲', tone: 'forest', description: '', tags: '', available: true, popular: false };
    var categories = ['breakfast', 'lunch', 'snacks', 'drinks'];
    openModal(
      '<div class="modal-head"><div><span class="eyebrow">Database · menu</span><h2>' +
        (m ? 'Edit meal' : 'Add meal') + '</h2><p>Prices are stored as numbers in Kenyan shillings.</p></div>' +
        '<button class="icon-btn" data-close-modal>' + icon('close') + '</button></div>' +
      '<form id="adminMealForm"><div class="modal-body"><div class="form-grid">' +
        adminField('name', 'Meal name', 'text', f.name, 'e.g. Ugali, Sukuma & Beef') +
        adminField('id', 'Meal ID (slug)', 'text', f.id, 'ugali-sukuma-beef') +
        adminField('price', 'Price (KSh)', 'number', f.price, '180') +
        adminField('prepMins', 'Preparation minutes', 'number', f.prepMins, '15') +
        '<label class="field"><span>Category</span><select name="category" class="admin-select">' +
        categories.map(function (c) {
          return '<option value="' + c + '"' + (f.category === c ? ' selected' : '') + '>' +
            c.charAt(0).toUpperCase() + c.slice(1) + '</option>';
        }).join('') + '</select></label>' +
        adminField('emoji', 'Emoji', 'text', f.emoji, '🍲') +
        adminField('tone', 'Colour tone', 'text', f.tone, 'forest') +
        '<label class="field field-wide"><span>Description</span><input type="text" name="description" value="' +
        esc(f.description || '') + '" placeholder="Short menu description"></label>' +
        adminField('tags', 'Tags (comma separated)', 'text', (f.tags || []).join ? (f.tags || []).join(', ') : '', 'Vegetarian, High protein') +
        '<label class="field"><span>Status</span><select name="available" class="admin-select">' +
          '<option value="true"' + (f.available ? ' selected' : '') + '>Available</option>' +
          '<option value="false"' + (!f.available ? ' selected' : '') + '>Sold out</option>' +
        '</select></label>' +
        '<label class="field"><span>Popular badge</span><select name="popular" class="admin-select">' +
          '<option value="false"' + (!f.popular ? ' selected' : '') + '>No</option>' +
          '<option value="true"' + (f.popular ? ' selected' : '') + '>Yes</option>' +
        '</select></label>' +
      '</div></div><div class="modal-foot">' +
        '<button type="button" class="btn btn-ghost" data-close-modal>Cancel</button>' +
        '<button type="submit" class="btn btn-primary">Save meal</button></div></form>', 'modal-lg');
  }

  function adminConfirm(title, message, attr, label) {
    openModal('<div class="modal-head"><div><span class="eyebrow">Confirm change</span><h2>' + esc(title) +
      '</h2><p>' + esc(message) + '</p></div><button class="icon-btn" data-close-modal>' + icon('close') +
      '</button></div><div class="modal-foot"><button class="btn btn-ghost" data-close-modal>Keep it</button>' +
      '<button class="btn btn-danger-soft" ' + attr + '>' + esc(label) + '</button></div>');
  }

  function renderPage() {
    if (!state.user) { showAuth(); return; }
    var page = $('#pageContent');
    if (state.route === 'menu') renderMenuPage(page);
    else if (state.route === 'orders') renderOrdersPage(page);
    else if (state.route === 'profile') renderProfilePage(page);
    else { state.route = 'dashboard'; renderDashboard(page); }
    updateNav();
    page.scrollTop = 0;
  }

  /* ------------------------------- Dashboard ------------------------------ */
  function renderDashboard(root) {
    var user = state.user;
    var active = activeOrders()[0];
    var spent = state.orders.reduce(function (sum, o) { return o.status === 'Cancelled' ? sum : sum + o.total; }, 0);
    var popular = state.menu.filter(function (m) { return m.popular; }).slice(0, 4);
    var recent = state.orders.slice(0, 3);
    var first = user.name.split(' ')[0];
    var dateLine = new Date().toLocaleDateString('en-KE', { weekday: 'long', day: 'numeric', month: 'long', year: 'numeric' });

    root.innerHTML =
      '<div class="greeting">' +
        '<div><span class="eyebrow">Student dashboard</span><h1>' + greeting() + ', <span>' + esc(first) + '</span>.</h1><p class="date">' + esc(dateLine) + '</p></div>' +
        '<a class="btn btn-primary" href="#/menu">' + icon('cart') + 'Start an order</a>' +
      '</div>' +
      '<section class="hero">' +
        '<div class="hero-copy"><span class="eyebrow">Today at the cafeteria</span><h2>Hot lunch,<br>zero queue.</h2>' +
          '<p>Pre-order before the 12:30 rush, pay on your phone, and pick up when your order is ready.</p>' +
          '<div class="hero-actions"><a class="btn btn-white" href="#/menu">Browse today’s menu ' + icon('arrow') + '</a>' +
          (active ? '<button class="btn btn-ghost" style="color:#dcefe3;border-color:rgba(255,255,255,.28)" data-order="' + esc(active.id) + '">Track ' + esc(active.code) + '</button>' : '') +
          '</div></div>' +
        '<div class="hero-visual"><div class="plate">🍛<span class="plate-tag"><span class="dot"></span>Freshly served</span></div></div>' +
      '</section>' +
      '<div class="stats-grid">' +
        stat('receipt', 'Orders placed', state.orders.length, 'All time') +
        stat('clock', 'Active orders', activeOrders().length, activeOrders().length ? 'Being prepared' : 'Nothing pending') +
        stat('cash', 'Total spent', C.formatKsh(spent), 'Excludes cancelled') +
        stat('star', 'Favourite', favouriteItem() || '—', 'Most ordered meal') +
      '</div>' +
      (active ? '<div class="section-head"><div><h2>Your active order</h2><p>Follow it from the kitchen to the counter.</p></div><a class="text-link" href="#/orders">All orders ' + icon('arrow') + '</a></div>' + activeOrderCard(active) : '') +
      '<div class="section-head"><div><h2>Popular right now</h2><p>What students are ordering today.</p></div><a class="text-link" href="#/menu">Full menu ' + icon('arrow') + '</a></div>' +
      '<div class="menu-grid">' + popular.map(menuCard).join('') + '</div>' +
      '<div class="section-head"><div><h2>Recent orders</h2><p>Your last three orders.</p></div><a class="text-link" href="#/orders">Order history ' + icon('arrow') + '</a></div>' +
      (recent.length ? '<div class="order-list-mini">' + recent.map(orderRow).join('') + '</div>' : '<div class="card empty-state"><div class="empty-emoji">🍽️</div><h3>No orders yet</h3><p>Your first pre-order will appear here.</p><a class="btn btn-primary" href="#/menu">Browse the menu</a></div>');
  }

  function stat(iconName, label, value, hint) {
    return '<div class="stat-card"><span class="stat-icon">' + icon(iconName) + '</span><div><small>' + esc(label) + '</small><strong>' + esc(value) + '</strong><em>' + esc(hint) + '</em></div></div>';
  }

  function favouriteItem() {
    var counts = {};
    state.orders.forEach(function (o) {
      if (o.status === 'Cancelled') return;
      o.items.forEach(function (i) { counts[i.name] = (counts[i.name] || 0) + i.qty; });
    });
    var best = Object.keys(counts).sort(function (a, b) { return counts[b] - counts[a]; })[0];
    return best || null;
  }

  function activeOrderCard(order) {
    var flow = ['Placed', 'Paid', 'Preparing', 'Ready', 'Collected'];
    var currentIndex = flow.indexOf(order.status);
    var steps = flow.slice(0, 4).map(function (s, i) { return miniStep(s, i, currentIndex); }).join('');
    return '<div class="card active-order">' +
      '<div class="active-order-main"><div class="order-kicker"><span class="pulse"></span> In progress</div>' +
      '<h3>' + esc(order.items.map(function (i) { return i.name; }).join(', ')) + '</h3>' +
      '<div class="order-code">' + esc(order.code) + '</div>' +
      '<div class="order-items">' + order.items.map(function (i) { return esc(i.qty) + ' × ' + esc(i.name); }).join(' · ') + '</div>' +
      '<div class="order-meta"><span class="meta-item">' + icon('clock') + ' Pickup ' + esc(order.pickupLabel || order.pickupSlot) + '</span>' +
      '<span class="meta-item">' + icon('cash') + ' ' + C.formatKsh(order.total) + '</span>' +
      '<span class="meta-item">' + icon('phone') + ' ' + esc(paymentLabel(order.paymentMethod)) + '</span></div>' +
      '<div style="display:flex;gap:8px;margin-top:18px;flex-wrap:wrap"><button class="btn btn-sm btn-primary" data-order="' + esc(order.id) + '">Track order</button>' +
      (C.canCancel(order.status) ? '<button class="btn btn-sm btn-ghost" data-cancel="' + esc(order.id) + '">Cancel</button>' : '') + '</div></div>' +
      '<div class="active-order-side"><h4>Order progress</h4><div class="mini-steps">' + steps + '</div></div></div>';
  }

  function miniStep(status, index, currentIndex) {
    var cls = index < currentIndex ? 'done' : index === currentIndex ? 'current' : '';
    var meta = C.STATUS_META[status];
    return '<div class="mini-step ' + cls + '"><strong style="font-size:12px">' + esc(meta.label) + '</strong><div style="font-size:10.5px;margin-top:1px;color:#6b756d">' + esc(meta.help) + '</div></div>';
  }

  function orderRow(order) {
    var emoji = order.items[0] ? order.items[0].emoji : '🍽️';
    var meta = C.STATUS_META[order.status] || C.STATUS_META.Placed;
    return '<button class="order-row" data-order="' + esc(order.id) + '" style="text-align:left;width:100%;cursor:pointer">' +
      '<span class="order-emoji">' + esc(emoji) + '</span>' +
      '<span class="order-row-main"><strong>' + esc(order.items.map(function (i) { return i.name; }).join(', ')) + '</strong>' +
      '<small>' + esc(order.code) + ' · ' + esc(timeAgo(order.createdAt)) + '</small></span>' +
      '<span class="order-row-side"><span class="status-chip status-' + esc(meta.tone) + '">' + esc(meta.label) + '</span><b>' + C.formatKsh(order.total) + '</b></span></button>';
  }

  function paymentLabel(method) {
    var m = C.PAYMENT_METHODS.filter(function (p) { return p.id === method; })[0];
    return m ? m.label : method;
  }

  /* --------------------------------- Menu --------------------------------- */
  function renderMenuPage(root) {
    root.innerHTML =
      '<div class="page-head"><div><span class="eyebrow">Order here</span><h1>Today’s menu</h1>' +
      '<p>Freshly prepared on campus. Prices include VAT; choose a pickup slot at checkout.</p></div>' +
      '<span class="summary-pill">' + esc(new Date().toLocaleDateString('en-KE', { weekday: 'long', day: 'numeric', month: 'short' })) + '</span></div>' +
      '<div class="menu-toolbar"><div class="chip-row">' + DATA.categories.map(function (cat) {
        return '<button class="chip ' + (state.category === cat.id ? 'is-active' : '') + '" data-cat="' + esc(cat.id) + '">' + icon(cat.icon) + esc(cat.label) + '</button>';
      }).join('') + '</div><span class="menu-count" id="menuCount"></span></div>' +
      '<div class="menu-grid" id="menuGrid"></div>';
    renderMenuGrid();
  }

  function filteredMenu() {
    var q = state.search.trim().toLowerCase();
    return state.menu.filter(function (item) {
      var inCat = state.category === 'all' || item.category === state.category;
      var tags = Array.isArray(item.tags) ? item.tags.join(' ') : '';
      var inSearch = !q || (item.name + ' ' + item.description + ' ' + tags).toLowerCase().indexOf(q) !== -1;
      return inCat && inSearch;
    });
  }

  function renderMenuGrid() {
    var grid = $('#menuGrid');
    if (!grid) return;
    var items = filteredMenu();
    $('#menuCount').textContent = items.length + ' item' + (items.length === 1 ? '' : 's');
    if (!items.length) {
      grid.innerHTML = '<div class="menu-empty"><div class="empty-emoji">🔍</div><h3>No meals match “' + esc(state.search) + '”</h3><p>Try another dish, drink or category.</p></div>';
      return;
    }
    grid.innerHTML = items.map(menuCard).join('');
  }

  function menuCard(item) {
    var qty = cartQty(item.id);
    var popular = item.popular ? '<span class="badge badge-popular">' + icon('star') + ' Popular</span>' : '<span></span>';
    return '<article class="menu-card ' + (item.available ? '' : 'is-unavailable') + '">' +
      '<div class="menu-media ' + toneClass(item.tone) + '"><div class="menu-badges">' + popular + (qty ? '<span class="badge">' + esc(qty) + ' in cart</span>' : '') + '</div>' +
      '<span class="menu-emoji">' + esc(item.emoji) + '</span>' + (item.available ? '' : '<div class="unavailable-veil"><span>Sold out</span></div>') + '</div>' +
      '<div class="menu-body"><div class="menu-title-row"><h3 class="menu-title">' + esc(item.name) + '</h3><span class="menu-price">' + C.formatKsh(item.price) + '</span></div>' +
      '<p class="menu-desc">' + esc(item.description) + '</p>' +
      '<div class="menu-tags">' + (Array.isArray(item.tags) ? item.tags : []).map(function (t) { return '<span class="tag">' + esc(t) + '</span>'; }).join('') + '</div>' +
      '<div class="menu-foot"><span class="prep-time">' + icon('clock') + esc(item.prepMins) + ' min</span>' +
      '<button class="add-btn" data-add="' + esc(item.id) + '" ' + (item.available ? '' : 'disabled') + '>' + icon('plus') + (qty ? 'Add more' : 'Add') + '</button></div></div></article>';
  }

  /* --------------------------------- Cart --------------------------------- */
  function saveCart() {
    if (!state.user) return;
    var key = STORE.cart + state.user.id;
    var stored = read(key, []);
    if (!Array.isArray(stored)) stored = [];
    var localIds = {};
    state.cart.forEach(function (line) { if (line && line.id != null) localIds[String(line.id)] = true; });
    var others = stored.filter(function (line) {
      return line && line.id != null && !localIds[String(line.id)];
    });
    write(key, others.concat(state.cart));
  }

  function saveOrders() {
    if (!state.user) return;
    var stored = read(STORE.orders, []);
    if (!Array.isArray(stored)) stored = [];
    var localIds = {};
    state.orders.forEach(function (o) { if (o && o.id != null) localIds[String(o.id)] = true; });
    var others = stored.filter(function (o) {
      return o && o.studentId !== state.user.id && o.id != null &&
        !localIds[String(o.id)] && !tombstones.orders[String(o.id)];
    });
    write(STORE.orders, others.concat(state.orders));
  }

  function addToCart(id) {
    var item = menuById(id);
    if (!item || !item.available) { toast('That item is sold out.', 'error'); return; }
    var line = state.cart.filter(function (l) { return l.id === id; })[0];
    if (line) {
      if (line.qty >= 20) { toast('Maximum quantity per item is 20.', 'error'); return; }
      line.qty += 1;
    } else {
      state.cart.push({ id: item.id, name: item.name, price: item.price, qty: 1, emoji: item.emoji, tone: item.tone });
    }
    saveCart();
    renderCart();
    renderMenuGrid();
    toast(item.name + ' added to your tray.');
  }

  function setQty(id, delta) {
    var line = state.cart.filter(function (l) { return l.id === id; })[0];
    if (!line) return;
    line.qty = Math.min(20, Math.max(0, line.qty + delta));
    if (line.qty === 0) state.cart = state.cart.filter(function (l) { return l.id !== id; });
    saveCart();
    renderCart();
    renderMenuGrid();
  }

  function removeLine(id) {
    state.cart = state.cart.filter(function (l) { return l.id !== id; });
    saveCart();
    renderCart();
    renderMenuGrid();
    toast('Item removed from your tray.', 'info');
  }

  function renderCart() {
    var count = C.cartCount(state.cart);
    var subtotal = C.cartSubtotal(state.cart);
    ['#cartCount', '#mobileCartCount'].forEach(function (sel) {
      var el = $(sel);
      if (!el) return;
      el.textContent = count;
      el.classList.toggle('is-hidden', count === 0);
    });
    var badge = $('#activeOrderBadge');
    if (badge) {
      var n = activeOrders().length;
      badge.textContent = n;
      badge.classList.toggle('is-hidden', n === 0);
    }
    var drawerCount = $('#drawerCount');
    if (drawerCount) drawerCount.textContent = count + ' item' + (count === 1 ? '' : 's');
    var body = $('#cartBody');
    var foot = $('#cartFoot');
    if (!body || !foot) return;

    if (!state.cart.length) {
      body.innerHTML = '<div class="cart-empty"><div><div class="empty-emoji">🥡</div><h3>Your tray is empty</h3>' +
        '<p>Add something from today’s menu and it will appear here.</p>' +
        '<a class="btn btn-primary btn-sm" href="#/menu" data-close-cart>Browse the menu</a></div></div>';
      foot.innerHTML = '<div class="cart-offer">' + icon('info') + ' <span>Pickup is free at the cafeteria counter.</span></div>' +
        '<button class="btn btn-primary btn-lg" disabled>Proceed to checkout</button>';
      return;
    }

    body.innerHTML = state.cart.map(function (line) {
      return '<div class="cart-line"><span class="cart-thumb ' + toneClass(line.tone) + '">' + esc(line.emoji) + '</span>' +
        '<div class="cart-line-main"><div class="cart-line-top"><strong>' + esc(line.name) + '</strong><b>' + C.formatKsh(line.price * line.qty) + '</b></div>' +
        '<small>' + C.formatKsh(line.price) + ' each</small>' +
        '<div class="cart-line-bottom"><span class="qty-control">' +
        '<button class="qty-btn" data-qty="' + esc(line.id) + '" data-delta="-1" aria-label="Reduce quantity of ' + esc(line.name) + '">' + icon('minus') + '</button>' +
        '<span class="qty-value">' + esc(line.qty) + '</span>' +
        '<button class="qty-btn" data-qty="' + esc(line.id) + '" data-delta="1" aria-label="Increase quantity of ' + esc(line.name) + '">' + icon('plus') + '</button></span>' +
        '<button class="remove-link" data-remove="' + esc(line.id) + '">Remove</button></div></div></div>';
    }).join('');

    foot.innerHTML = '<div class="cart-offer">' + icon('clock') + ' <span>Order now for pickup from <strong>' + esc(nextSlotLabel()) + '</strong>.</span></div>' +
      '<div class="total-row"><span>Subtotal (' + count + ' item' + (count === 1 ? '' : 's') + ')</span><b>' + C.formatKsh(subtotal) + '</b></div>' +
      '<div class="fee-note">No service fee · Pay on checkout</div>' +
      '<button class="btn btn-primary btn-lg" id="checkoutBtn">Proceed to checkout ' + icon('arrow') + '</button>';
  }

  function nextSlotLabel() {
    var slots = C.pickupSlots(new Date(), 4);
    return slots[1] ? slots[1].label : 'the next available slot';
  }

  function openCart() {
    if (!state.user) return;
    clearToasts();
    $('#cartDrawer').classList.add('is-open');
    $('#cartDrawer').setAttribute('aria-hidden', 'false');
    $('#cartDrawer').removeAttribute('inert');
    $('#cartOverlay').classList.add('is-open');
    document.body.style.overflow = 'hidden';
    renderCart();
    setTimeout(function () { var b = $('#closeCartBtn'); if (b) b.focus(); }, 50);
  }

  function closeCart() {
    $('#cartDrawer').classList.remove('is-open');
    $('#cartDrawer').setAttribute('aria-hidden', 'true');
    $('#cartDrawer').setAttribute('inert', '');
    $('#cartOverlay').classList.remove('is-open');
    if (!$('#modalRoot').firstChild) document.body.style.overflow = '';
  }

  /* ------------------------------- Checkout ------------------------------- */
  function openCheckout() {
    if (!state.cart.length) { toast('Add at least one item before checkout.', 'error'); return; }
    state.checkout = {
      pickupSlot: 'asap',
      pickupLabel: 'As soon as possible',
      paymentMethod: 'mpesa',
      phone: state.user.phone
    };
    closeCart();
    renderCheckoutModal();
  }

  function renderCheckoutModal() {
    var slots = C.pickupSlots(new Date(), 6);
    var subtotal = C.cartSubtotal(state.cart);
    var lines = state.cart.map(function (l) {
      return '<div class="order-summary-line"><span>' + esc(l.qty) + ' × ' + esc(l.name) + '</span><span>' + C.formatKsh(l.price * l.qty) + '</span></div>';
    }).join('');

    openModal(
      '<div class="modal-head"><div><span class="eyebrow">Checkout</span><h2>Confirm your order</h2><p>Choose when you will collect and how you want to pay.</p></div>' +
      '<button class="icon-btn" data-close-modal aria-label="Close checkout">' + icon('close') + '</button></div>' +
      '<div class="modal-body"><div class="checkout-grid">' +
        '<section class="checkout-section"><h3>1 · Pickup time</h3><div class="slot-grid">' +
          slots.map(function (s, i) {
            var active = (i === 0 && state.checkout.pickupSlot === 'asap') || state.checkout.pickupSlot === s.value;
            return '<button class="slot ' + (active ? 'is-active' : '') + '" data-slot="' + esc(s.value) + '" data-slot-label="' + esc(s.label) + '"><strong>' + esc(s.label) + '</strong><small>' + esc(s.hint) + '</small></button>';
          }).join('') + '</div></section>' +
        '<section class="checkout-section"><h3>2 · Payment method</h3><div class="pay-grid">' +
          C.PAYMENT_METHODS.map(function (p) {
            return '<button class="pay-option ' + (state.checkout.paymentMethod === p.id ? 'is-active' : '') + '" data-pay="' + esc(p.id) + '">' + icon(p.icon) + '<strong>' + esc(p.label) + '</strong><small>' + esc(p.hint) + '</small></button>';
          }).join('') + '</div>' +
          '<label class="field ' + (state.checkout.paymentMethod === 'mpesa' ? '' : 'is-hidden') + '" id="payPhoneWrap"><span>M-Pesa number</span><input type="tel" id="payPhone" value="' + esc(state.checkout.phone) + '" placeholder="0712 345 678"></label>' +
          '<div class="pay-note">' + icon('shield') + ' <span>Payment is confirmed by the cashier or gateway before preparation starts. You can cancel while the order is <strong>Placed</strong> or <strong>Paid</strong>.</span></div>' +
        '</section>' +
        '<section class="checkout-section"><h3>3 · Order summary</h3><div class="order-summary-box">' + lines +
          '<div class="order-summary-line total"><span>Total</span><span>' + C.formatKsh(subtotal) + '</span></div></div></section>' +
        '<div class="field-error" id="checkoutError"></div>' +
      '</div></div>' +
      '<div class="modal-foot checkout-foot"><button class="btn btn-ghost" data-close-modal>Back to menu</button>' +
      '<button class="btn btn-primary" id="placeOrderBtn">' + icon('check') + ' Place order · ' + C.formatKsh(subtotal) + '</button></div>',
      'modal-lg'
    );
  }

  function setSlot(value) {
    state.checkout.pickupSlot = value;
    $$('#modalRoot .slot').forEach(function (el) { el.classList.toggle('is-active', el.getAttribute('data-slot') === value); });
  }

  function setPayment(method) {
    state.checkout.paymentMethod = method;
    $$('#modalRoot .pay-option').forEach(function (el) { el.classList.toggle('is-active', el.getAttribute('data-pay') === method); });
    var wrap = $('#payPhoneWrap');
    if (wrap) wrap.classList.toggle('is-hidden', method !== 'mpesa');
  }

  /* --------------------------- Payment facade ----------------------------- */
  /* Integration seam: Member 2 replaces these mock gateways with the real
   * M-Pesa Daraja / card processor calls. The student UI only depends on the
   * PaymentFacade interface, which is the Facade pattern required by the brief. */
  function MpesaGateway() {}
  MpesaGateway.prototype.charge = function (amount, phone) {
    return new Promise(function (resolve) {
      setTimeout(function () {
        resolve({ ok: true, pending: false, reference: 'MP' + Date.now().toString().slice(-8), message: 'STK push confirmed for ' + phone });
      }, 1500);
    });
  };
  function CardGateway() {}
  CardGateway.prototype.charge = function (amount) {
    return new Promise(function (resolve) {
      setTimeout(function () {
        resolve({ ok: true, pending: false, reference: 'CD' + Date.now().toString().slice(-8), message: 'Card authorisation approved' });
      }, 1500);
    });
  };
  function CashGateway() {}
  CashGateway.prototype.charge = function () {
    return Promise.resolve({ ok: true, pending: true, reference: 'CASH-' + Date.now().toString().slice(-5), message: 'Pay at the counter on collection' });
  };
  function PaymentFacade() {
    this.gateways = { mpesa: new MpesaGateway(), card: new CardGateway(), cash: new CashGateway() };
  }
  PaymentFacade.prototype.pay = function (method, amount, phone) {
    var gateway = this.gateways[method];
    if (!gateway) return Promise.resolve({ ok: false, message: 'Unsupported payment method' });
    return gateway.charge(amount, phone);
  };
  var payments = new PaymentFacade();

  function placeOrder() {
    var errEl = $('#checkoutError');
    var validation = C.validateOrder({
      cart: state.cart,
      pickupSlot: state.checkout.pickupSlot,
      paymentMethod: state.checkout.paymentMethod
    });
    if (!validation.valid) {
      if (errEl) { errEl.textContent = Object.keys(validation.errors).map(function (k) { return validation.errors[k]; }).join(' '); errEl.classList.add('is-visible'); }
      return;
    }
    if (state.checkout.paymentMethod === 'mpesa') {
      var phone = C.normalisePhone($('#payPhone') ? $('#payPhone').value : state.checkout.phone);
      if (!/^(?:\+254|0)(?:7\d{8}|1\d{8})$/.test(phone)) {
        if (errEl) { errEl.textContent = 'Enter a valid M-Pesa number, for example 0712 345 678.'; errEl.classList.add('is-visible'); }
        return;
      }
      state.checkout.phone = phone;
    }

    var amount = C.cartSubtotal(state.cart);
    var method = state.checkout.paymentMethod;
    var btn = $('#placeOrderBtn');
    if (btn) { btn.disabled = true; btn.textContent = 'Processing…'; }
    state.paymentPending = true;
    openProcessingModal(method, amount, state.checkout.phone);

    payments.pay(method, amount, state.checkout.phone).then(function (result) {
      state.paymentPending = false;
      if (!result.ok) { openPaymentFailure(result.message); return; }
      var recheck = recheckCartForCheckout();
      if (!recheck.ok) {
        closeModal();
        toast('Unavailable: ' + recheck.name + ' is no longer on the menu. Your order was not placed.', 'error');
        renderCart();
        renderMenuGrid();
        renderPage();
        return;
      }
      if (recheck.changed) {
        saveCart();
        toast('Prices were refreshed from the current menu.', 'info');
      }
      var order = buildOrder(result);
      state.orders.unshift(order);
      saveOrders();
      state.cart = [];
      saveCart();
      renderCart();
      renderPage();
      showOrderSuccess(order);
    }).catch(function (err) {
      state.paymentPending = false;
      openPaymentFailure(err && err.message ? err.message : 'The payment gateway could not be reached.');
    });
  }

  function openPaymentFailure(message) {
    openModal('<div class="modal-head"><div><h2>Payment could not be completed</h2><p>' + esc(message || 'Please try again.') + '</p></div>' +
      '<button class="icon-btn" data-close-modal aria-label="Close">' + icon('close') + '</button></div>' +
      '<div class="modal-foot"><button class="btn btn-primary" data-reopen-checkout>Back to checkout</button></div>');
  }

  /* Re-read the menu immediately before creating an order so a price change or
   * sold-out meal in another tab cannot be baked into a new order. */
  function recheckCartForCheckout() {
    var menu = read(STORE.menu, null);
    if (Array.isArray(menu) && menu.length) state.menu = menu;
    else menu = state.menu;
    var changed = false;
    for (var i = 0; i < state.cart.length; i++) {
      var line = state.cart[i];
      var item = menuById(line.id);
      if (!item || !item.available) {
        return { ok: false, name: (item && item.name) || line.name || line.id || 'That meal' };
      }
      if (Number(line.price) !== Number(item.price)) {
        line.price = Number(item.price);
        line.name = item.name;
        line.emoji = item.emoji || line.emoji;
        line.tone = item.tone || line.tone;
        changed = true;
      }
    }
    return { ok: true, changed: changed };
  }

  function openProcessingModal(method, amount, phone) {
    var label = paymentLabel(method);
    openModal(
      '<div class="modal-body"><div class="processing"><div class="processing-spinner"></div>' +
      '<h3>Confirming your ' + esc(label) + ' payment</h3>' +
      '<p>' + (method === 'mpesa' ? 'An M-Pesa request has been sent to <strong>' + esc(phone || 'your phone') + '</strong>. Enter your PIN to authorise ' + C.formatKsh(amount) + '.' : method === 'card' ? 'Authorising ' + C.formatKsh(amount) + ' with the card gateway.' : 'Recording your cash order.') + '</p>' +
      '<span class="pay-badge">' + icon(method === 'mpesa' ? 'phone' : method === 'card' ? 'card' : 'cash') + esc(label) + ' · ' + C.formatKsh(amount) + '</span>' +
      '</div></div>'
    );
  }

  function buildOrder(payment) {
    var now = new Date();
    var items = state.cart.map(function (l) {
      var item = menuById(l.id);
      return { id: l.id, name: l.name, price: l.price, qty: l.qty, emoji: l.emoji || (item && item.emoji), tone: l.tone || (item && item.tone) };
    });
    var subtotal = C.cartSubtotal(items);
    /* Sequence must be global across every student, not this student's filtered
     * view, otherwise two students could receive the same order code. */
    var allOrders = read(STORE.orders, []);
    var todayOrders = (Array.isArray(allOrders) ? allOrders : []).filter(function (o) {
      return new Date(o.createdAt).toDateString() === now.toDateString();
    });
    var maxSequence = todayOrders.reduce(function (max, o) {
      var n = parseInt(String(o.code || '').slice(-3), 10);
      return isNaN(n) ? max : Math.max(max, n);
    }, 0);
    var sequence = maxSequence + 1;
    var paid = payment && !payment.pending;
    var timeline = [{ status: 'Placed', at: now.toISOString() }];
    if (paid) timeline.push({ status: 'Paid', at: new Date(now.getTime() + 1500).toISOString() });
    return {
      id: uid('ord'),
      code: C.generateOrderCode(sequence, now),
      studentId: state.user.id,
      items: items,
      subtotal: subtotal,
      total: subtotal,
      pickupSlot: state.checkout.pickupSlot,
      pickupLabel: state.checkout.pickupSlot === 'asap' ? 'As soon as possible' : state.checkout.pickupSlot,
      paymentMethod: state.checkout.paymentMethod,
      paymentStatus: paid ? 'paid' : 'pending',
      paymentStatusDetail: paid ? 'Payment confirmed; queued for the kitchen.' :
        (state.checkout.paymentMethod === 'cash' ? 'Pay at the counter on collection.' : 'Awaiting payment confirmation.'),
      paymentRef: payment ? payment.reference : null,
      status: paid ? 'Paid' : 'Placed',
      createdAt: now.toISOString(),
      timeline: timeline
    };
  }

  function showOrderSuccess(order) {
    var copy = order.paymentMethod === 'cash'
      ? 'Your order <strong>' + esc(order.code) + '</strong> is recorded. Please pay at the counter when you collect your meal.'
      : 'Your order <strong>' + esc(order.code) + '</strong> has been sent to the kitchen. We will update the status as it is prepared.';
    openModal(
      '<div class="modal-body"><div class="processing"><div class="success-mark">' + icon('check') + '</div>' +
      '<h3>Order confirmed</h3><p>' + copy + '</p>' +
      '<div class="order-summary-box" style="width:100%;max-width:340px;text-align:left;margin-top:14px">' +
        order.items.map(function (i) { return '<div class="order-summary-line"><span>' + esc(i.qty) + ' × ' + esc(i.name) + '</span><span>' + C.formatKsh(i.price * i.qty) + '</span></div>'; }).join('') +
        '<div class="order-summary-line total"><span>Total</span><span>' + C.formatKsh(order.total) + '</span></div></div>' +
      '<p style="margin-top:12px">Pickup: <strong>' + esc(order.pickupLabel) + '</strong> · ' + esc(paymentLabel(order.paymentMethod)) + '</p>' +
      '</div></div>' +
      '<div class="modal-foot"><button class="btn btn-ghost" data-close-modal data-go-menu>Order more</button>' +
      '<button class="btn btn-primary" data-order="' + esc(order.id) + '">Track order ' + icon('arrow') + '</button></div>'
    );
  }

  /* --------------------------------- Orders ------------------------------- */
  function renderOrdersPage(root) {
    var filtered = state.orders.filter(function (o) {
      if (state.orderFilter === 'all') return true;
      if (state.orderFilter === 'active') return C.STATUS_ACTIVE.indexOf(o.status) !== -1;
      if (state.orderFilter === 'completed') return o.status === 'Collected';
      if (state.orderFilter === 'cancelled') return o.status === 'Cancelled';
      return true;
    });
    var filters = [
      { id: 'all', label: 'All orders' },
      { id: 'active', label: 'Active' },
      { id: 'completed', label: 'Completed' },
      { id: 'cancelled', label: 'Cancelled' }
    ];
    root.innerHTML =
      '<div class="page-head"><div><span class="eyebrow">Order history</span><h1>My orders</h1>' +
      '<p>Track an order, repeat a favourite meal, or check what you have spent.</p></div>' +
      '<a class="btn btn-primary" href="#/menu">' + icon('plus') + 'New order</a></div>' +
      '<div class="orders-toolbar"><div class="chip-row">' + filters.map(function (f) {
        return '<button class="chip ' + (state.orderFilter === f.id ? 'is-active' : '') + '" data-filter="' + f.id + '">' + f.label + '</button>';
      }).join('') + '</div>' +
      '<div class="orders-summary"><span class="summary-pill"><b>' + state.orders.length + '</b> total</span><span class="summary-pill"><b>' + activeOrders().length + '</b> active</span></div></div>' +
      (filtered.length ? filtered.map(orderCard).join('') :
        '<div class="card empty-state"><div class="empty-emoji">🧾</div><h3>No orders in this view</h3><p>When you place an order it will appear here with its live status.</p><a class="btn btn-primary" href="#/menu">Browse the menu</a></div>');
  }

  function orderCard(order) {
    var emoji = order.items[0] ? order.items[0].emoji : '🍽️';
    var tone = order.items[0] ? order.items[0].tone : 'earth';
    return '<article class="order-card"><div class="order-card-emoji ' + toneClass(tone) + '">' + esc(emoji) + '</div>' +
      '<div class="order-card-body"><div class="order-card-top"><h3>' + esc(order.code) + '</h3>' + statusChip(order.status) + '</div>' +
      '<div class="order-card-meta"><span>' + icon('clock') + esc(timeAgo(order.createdAt)) + '</span><span>' + icon('bowl') + esc(order.items.length) + ' item' + (order.items.length === 1 ? '' : 's') + '</span><span>' + icon('cash') + esc(paymentLabel(order.paymentMethod)) + '</span><span>' + icon('receipt') + 'Pickup ' + esc(order.pickupLabel || order.pickupSlot) + '</span></div>' +
      '<div class="order-card-meta" style="margin-top:4px"><span style="color:var(--ink-soft)">' + order.items.map(function (i) { return esc(i.qty) + ' × ' + esc(i.name); }).join(' · ') + '</span></div></div>' +
      '<div class="order-card-actions"><span class="price">' + C.formatKsh(order.total) + '</span>' +
      '<button class="btn btn-sm btn-ghost" data-order="' + esc(order.id) + '">View</button>' +
      '<button class="btn btn-sm btn-soft" data-reorder="' + esc(order.id) + '">Reorder</button></div></article>';
  }

  function openOrder(id) {
    var order = state.orders.filter(function (o) { return o.id === id; })[0];
    if (!order) return;
    closeCart();
    var flow = ['Placed', 'Paid', 'Preparing', 'Ready', 'Collected'];
    var cancelled = order.status === 'Cancelled';
    var current = flow.indexOf(order.status);
    var times = {};
    order.timeline.forEach(function (t) { times[t.status] = t.at; });
    var timeline = cancelled
      ? '<div class="tl-step done"><span class="tl-dot"></span><div><strong>Order cancelled</strong><small>' + esc(fmtDateTime(times.Cancelled || order.createdAt)) + '</small></div></div>'
      : flow.map(function (s, i) {
          var cls = i < current ? 'done' : i === current ? 'current' : '';
          var t = times[s];
          var meta = C.STATUS_META[s];
          return '<div class="tl-step ' + cls + '"><span class="tl-dot"></span><div><strong>' + esc(meta.label) + '</strong><small>' + esc(t ? fmtDateTime(t) : meta.help) + '</small></div></div>';
        }).join('');

    openModal(
      '<div class="modal-head"><div><span class="eyebrow">Order details</span><h2>' + esc(order.code) + '</h2><p>Placed ' + esc(fmtDateTime(order.createdAt)) + '</p></div>' +
      '<button class="icon-btn" data-close-modal aria-label="Close order">' + icon('close') + '</button></div>' +
      '<div class="modal-body"><div class="order-hero"><span class="order-emoji">' + esc(order.items[0] ? order.items[0].emoji : '🍽️') + '</span>' +
      '<div><h3>' + order.items.map(function (i) { return esc(i.name); }).join(', ') + '</h3><p>' + order.items.map(function (i) { return esc(i.qty) + ' × ' + esc(i.name); }).join(' · ') + '</p></div>' + statusChip(order.status) + '</div>' +
      '<div class="timeline">' + timeline + '</div>' +
      '<div class="order-detail-grid"><div class="detail-block"><h4>Pickup</h4><p><strong>' + esc(order.pickupLabel || order.pickupSlot) + '</strong><br>Cafeteria collection counter</p></div>' +
      '<div class="detail-block"><h4>Payment</h4><p><strong>' + esc(paymentLabel(order.paymentMethod)) + '</strong><br>' + esc(paymentStatusLabel(order)) + (order.paymentRef ? ' · ' + esc(order.paymentRef) : '') + '</p></div></div>' +
      '<div class="order-summary-box" style="margin-top:16px">' + order.items.map(function (i) {
        return '<div class="order-summary-line"><span>' + esc(i.qty) + ' × ' + esc(i.name) + '</span><span>' + C.formatKsh(i.price * i.qty) + '</span></div>';
      }).join('') + '<div class="order-summary-line total"><span>Total</span><span>' + C.formatKsh(order.total) + '</span></div></div>' +
      '</div>' +
      '<div class="modal-foot">' +
        (C.nextStatus(order.status) ?
          '<button class="btn btn-soft" data-advance="' + esc(order.id) + '">Demo: mark ' + esc(C.STATUS_META[C.nextStatus(order.status)].label) + '</button>' : '') +
        (C.canCancel(order.status) ? '<button class="btn btn-danger-soft" data-cancel="' + esc(order.id) + '">Cancel order</button>' : '') +
        '<button class="btn btn-ghost" data-reorder="' + esc(order.id) + '">Reorder</button>' +
        '<button class="btn btn-primary" data-close-modal>Close</button></div>',
      'modal-lg'
    );
  }

  function advanceOrder(id) {
    var order = state.orders.filter(function (o) { return o.id === id; })[0];
    if (!order) return;
    var next = C.nextStatus(order.status);
    if (!next || !C.canTransition(order.status, next)) { toast('This order cannot move forward.', 'error'); return; }
    order.status = next;
    if (next === 'Paid') order.paymentStatus = 'paid';
    order.timeline.push({ status: next, at: new Date().toISOString() });
    saveOrders();
    openOrder(id);
    renderPage();
    toast('Order ' + order.code + ' is now ' + C.STATUS_META[next].label + '.', 'info');
  }

  function confirmCancel(id) {
    var order = state.orders.filter(function (o) { return o.id === id; })[0];
    if (!order) return;
    openModal('<div class="modal-head"><div><span class="eyebrow">Cancel order</span><h2>Cancel ' + esc(order.code) + '?</h2><p>This cannot be undone. Any payment already made would be refunded to the original method.</p></div>' +
      '<button class="icon-btn" data-close-modal>' + icon('close') + '</button></div>' +
      '<div class="modal-foot"><button class="btn btn-ghost" data-close-modal>Keep order</button>' +
      '<button class="btn btn-danger-soft" data-confirm-cancel="' + order.id + '">Yes, cancel order</button></div>');
  }

  function cancelOrder(id) {
    var order = state.orders.filter(function (o) { return o.id === id; })[0];
    if (!order || !C.canCancel(order.status)) { toast('This order can no longer be cancelled.', 'error'); return; }
    order.status = 'Cancelled';
    order.paymentStatus = order.paymentStatus === 'paid' ? 'refunded' : 'cancelled';
    order.timeline.push({ status: 'Cancelled', at: new Date().toISOString() });
    saveOrders();
    closeModal();
    renderPage();
    renderCart();
    toast('Order ' + order.code + ' cancelled.', 'info');
  }

  function reorder(id) {
    var order = state.orders.filter(function (o) { return o.id === id; })[0];
    if (!order) return;
    var added = 0;
    order.items.forEach(function (line) {
      var item = menuById(line.id);
      if (!item || !item.available) return;
      var existing = state.cart.filter(function (l) { return l.id === line.id; })[0];
      if (existing) existing.qty = Math.min(20, existing.qty + line.qty);
      else state.cart.push({ id: item.id, name: item.name, price: item.price, qty: Math.min(20, line.qty), emoji: item.emoji, tone: item.tone });
      added += 1;
    });
    saveCart();
    renderCart();
    renderMenuGrid();
    closeModal();
    if (added) { openCart(); toast('Items added back to your tray.'); }
    else toast('Those items are not available today.', 'error');
  }

  /* -------------------------------- Profile ------------------------------- */
  function renderProfilePage(root) {
    var user = state.user;
    var orders = state.orders.filter(function (o) { return o.status !== 'Cancelled'; });
    var spent = orders.reduce(function (s, o) { return s + o.total; }, 0);
    var prefs = user.prefs || { orderUpdates: true, smsReceipts: true, emailReceipts: false };
    root.innerHTML =
      '<div class="page-head"><div><span class="eyebrow">Your account</span><h1>Profile</h1>' +
      '<p>Manage your student details, notification preferences and prototype data.</p></div></div>' +
      '<div class="profile-grid">' +
        '<section class="card profile-card"><div class="profile-identity"><span class="avatar profile-avatar">' + initials(user.name) + '</span>' +
          '<div><h2>' + esc(user.name) + '</h2><p>' + esc(user.regNo) + ' · BCT 2.1</p></div></div>' +
          '<div class="detail-list">' +
            detail('Registration number', user.regNo) +
            detail('Email address', user.email) +
            detail('Phone number', user.phone) +
            detail('Member since', fmtDate(user.createdAt)) +
            detail('Orders placed', state.orders.length) +
            detail('Total spent', C.formatKsh(spent)) +
          '</div>' +
          '<div class="profile-actions"><button class="btn btn-sm btn-primary" data-edit-phone>' + icon('edit') + 'Edit phone</button>' +
          '<button class="btn btn-sm btn-ghost" data-change-password>Change password</button></div>' +
        '</section>' +
        '<div style="display:grid;gap:18px">' +
          '<section class="card profile-card"><div class="section-head" style="margin:0 0 14px"><div><h2 style="font-size:15px">Account &amp; preferences</h2><p>Applies to this device in the prototype.</p></div></div>' +
            '<div class="settings-list">' +
              setting('orderUpdates', 'Order status updates', 'In-app updates as your meal is prepared.', prefs.orderUpdates) +
              setting('smsReceipts', 'SMS receipts', 'Send the order code and receipt by SMS.', prefs.smsReceipts) +
              setting('emailReceipts', 'Email receipts', 'Email a copy of each receipt.', prefs.emailReceipts) +
            '</div></section>' +
          '<section class="card profile-card"><div class="section-head" style="margin:0 0 14px"><div><h2 style="font-size:15px">Data &amp; privacy</h2><p>Student records are handled under the Kenya Data Protection Act, 2019.</p></div></div>' +
            '<p class="helper" style="margin-bottom:14px">This prototype stores data in your browser only. Production would use encrypted server storage, role-based access and audit logs. You may request access, correction or deletion of your data.</p>' +
            '<div class="profile-actions"><button class="btn btn-sm btn-ghost" data-privacy>Privacy notice</button>' +
            '<button class="btn btn-sm btn-danger-soft" data-reset>Reset prototype data</button></div></section>' +
          '<section class="card profile-card" style="display:flex;align-items:center;justify-content:space-between;gap:14px"><div><strong style="font-size:13px">Signed in as ' + esc(user.regNo) + '</strong><p class="helper" style="margin-top:3px">Sign out on this device.</p></div>' +
            '<button class="btn btn-sm btn-ghost" id="logoutProfile">' + icon('logout') + 'Sign out</button></section>' +
        '</div>' +
      '</div>' +
      '<p class="helper" style="margin-top:22px;text-align:center">Member 1 module · Ordering and User Management · CCS 3201 Group 3</p>';
  }

  function detail(label, value) {
    return '<div class="detail-row"><span>' + esc(label) + '</span><strong>' + esc(value) + '</strong></div>';
  }

  function setting(key, title, description, on) {
    return '<div class="setting-row"><div><strong>' + esc(title) + '</strong><small>' + esc(description) + '</small></div>' +
      '<button class="switch ' + (on ? 'is-on' : '') + '" data-switch="' + key + '" role="switch" aria-checked="' + (on ? 'true' : 'false') + '" aria-label="' + esc(title) + '"></button></div>';
  }

  function toggleSetting(key) {
    state.user.prefs = state.user.prefs || { orderUpdates: true, smsReceipts: true, emailReceipts: false };
    state.user.prefs[key] = !state.user.prefs[key];
    var idx = state.users.map(function (u) { return u.id; }).indexOf(state.user.id);
    if (idx !== -1) state.users[idx] = state.user;
    write(STORE.users, state.users);
    var btn = $('[data-switch="' + key + '"]');
    if (btn) {
      btn.classList.toggle('is-on', state.user.prefs[key]);
      btn.setAttribute('aria-checked', String(state.user.prefs[key]));
    }
    toast((state.user.prefs[key] ? 'Enabled ' : 'Disabled ') + key.replace(/([A-Z])/g, ' $1').toLowerCase() + '.', 'info');
  }

  function editPhoneModal() {
    openModal('<div class="modal-head"><div><span class="eyebrow">Contact details</span><h2>Edit phone number</h2><p>Used for M-Pesa prompts and order updates.</p></div>' +
      '<button class="icon-btn" data-close-modal>' + icon('close') + '</button></div>' +
      '<form id="editPhoneForm"><div class="modal-body"><label class="field"><span>Phone number</span>' +
      '<input type="tel" name="phone" value="' + esc(state.user.phone) + '" placeholder="0712 345 678" required>' +
      '<em class="field-error" data-error-for="phone"></em></label></div>' +
      '<div class="modal-foot"><button type="button" class="btn btn-ghost" data-close-modal>Cancel</button>' +
      '<button type="submit" class="btn btn-primary">Save changes</button></div></form>');
  }

  function savePhone(form) {
    var phone = C.normalisePhone(form.elements.phone.value);
    if (!/^(?:\+254|0)(?:7\d{8}|1\d{8})$/.test(phone)) {
      var el = form.querySelector('[data-error-for="phone"]');
      el.textContent = 'Use a Kenyan number such as 0712 345 678.';
      el.classList.add('is-visible');
      return;
    }
    state.user.phone = phone;
    var idx = state.users.map(function (u) { return u.id; }).indexOf(state.user.id);
    if (idx !== -1) state.users[idx] = state.user;
    write(STORE.users, state.users);
    closeModal();
    renderPage();
    toast('Phone number updated.');
  }

  function changePasswordModal() {
    openModal('<div class="modal-head"><div><span class="eyebrow">Account security</span><h2>Change password</h2><p>Use at least 8 characters. Demo data is stored locally.</p></div>' +
      '<button class="icon-btn" data-close-modal>' + icon('close') + '</button></div>' +
      '<form id="changePasswordForm"><div class="modal-body" style="display:grid;gap:14px">' +
      '<label class="field"><span>Current password</span><input type="password" name="current" required><em class="field-error" data-error-for="current"></em></label>' +
      '<label class="field"><span>New password</span><input type="password" name="next" required><em class="field-error" data-error-for="next"></em></label>' +
      '<label class="field"><span>Confirm new password</span><input type="password" name="confirm" required><em class="field-error" data-error-for="confirm"></em></label>' +
      '</div><div class="modal-foot"><button type="button" class="btn btn-ghost" data-close-modal>Cancel</button>' +
      '<button type="submit" class="btn btn-primary">Update password</button></div></form>');
  }

  function savePassword(form) {
    var current = form.elements.current.value;
    var next = form.elements.next.value;
    var confirm = form.elements.confirm.value;
    if (state.user.passwordHash !== digest(current)) {
      form.querySelector('[data-error-for="current"]').textContent = 'That is not your current password.';
      return;
    }
    if (next.length < 8) {
      form.querySelector('[data-error-for="next"]').textContent = 'Use at least 8 characters.';
      return;
    }
    if (next !== confirm) {
      form.querySelector('[data-error-for="confirm"]').textContent = 'Passwords do not match.';
      return;
    }
    state.user.passwordHash = digest(next);
    var idx = state.users.map(function (u) { return u.id; }).indexOf(state.user.id);
    if (idx !== -1) state.users[idx] = state.user;
    write(STORE.users, state.users);
    closeModal();
    toast('Password updated.');
  }

  function privacyModal() {
    openModal('<div class="modal-head"><div><span class="eyebrow">Kenya Data Protection Act, 2019</span><h2>Privacy notice</h2></div>' +
      '<button class="icon-btn" data-close-modal>' + icon('close') + '</button></div>' +
      '<div class="modal-body"><div class="detail-block" style="line-height:1.7;font-size:12.5px;color:var(--ink-soft)">' +
      '<p><strong>What we collect.</strong> Your name, registration number, email, phone number and order history.</p>' +
      '<p style="margin-top:9px"><strong>Why we collect it.</strong> To create your account, prepare and hand over orders, process payment and send status updates.</p>' +
      '<p style="margin-top:9px"><strong>Who sees it.</strong> Cafeteria staff see the order and pickup name; the payment provider sees the amount and phone number. We do not sell personal data.</p>' +
      '<p style="margin-top:9px"><strong>Your rights.</strong> You may request access, correction or deletion, and may withdraw consent for optional messages. Contact the Data Protection Officer at the university.</p>' +
      '<p style="margin-top:9px"><strong>Prototype note.</strong> This build stores all data in this browser’s localStorage. No data leaves this device.</p>' +
      '</div></div><div class="modal-foot"><button class="btn btn-primary" data-close-modal>Understood</button></div>');
  }

  function resetModal() {
    openModal('<div class="modal-head"><div><span class="eyebrow">Prototype data</span><h2>Reset all local data?</h2><p>This deletes the demo account, orders and cart from this browser, then reloads the prototype.</p></div>' +
      '<button class="icon-btn" data-close-modal>' + icon('close') + '</button></div>' +
      '<div class="modal-foot"><button class="btn btn-ghost" data-close-modal>Keep my data</button>' +
      '<button class="btn btn-danger-soft" data-confirm-reset>Reset and reload</button></div>');
  }

  function resetData() {
    [STORE.users, STORE.session, STORE.orders, STORE.menu].forEach(remove);
    Object.keys(localStorage).forEach(function (key) {
      if (key.indexOf(STORE.cart) === 0) remove(key);
    });
    location.hash = '';
    location.reload();
  }

  /* ---------------------------- Admin mutations ---------------------------- */
  function adminDeleteUser(id) {
    if (id === state.user.id) { toast('You cannot delete the signed-in administrator.', 'error'); return; }
    state.users = state.users.filter(function (u) { return u.id !== id; });
    saveUsers();
    closeModal();
    renderAdminPage();
    toast('User record deleted.', 'info');
  }

  function adminDeleteMeal(id) {
    state.menu = state.menu.filter(function (m) { return m.id !== id; });
    saveMenu();
    closeModal();
    renderAdminPage();
    toast('Meal removed from the catalogue.', 'info');
  }

  function adminToggleMeal(id) {
    state.menu.forEach(function (m) {
      if (m.id === id) m.available = !m.available;
    });
    saveMenu();
    renderAdminPage();
    toast('Availability updated.', 'success');
  }

  function adminAdvanceOrder(id) {
    var order = state.orders.filter(function (o) { return o.id === id; })[0];
    if (!order) return;
    var next = C.nextStatus(order.status);
    if (!next) return;
    order.status = next;
    order.timeline = order.timeline || [];
    order.timeline.push({ status: next, at: new Date().toISOString() });
    saveAdminOrders();
    renderAdminPage();
    toast('Order ' + order.code + ' moved to ' + C.STATUS_META[next].label + '.', 'success');
  }

  function adminCancelOrder(id) {
    var order = state.orders.filter(function (o) { return o.id === id; })[0];
    if (!order || !C.canCancel(order.status)) return;
    order.status = 'Cancelled';
    order.timeline = order.timeline || [];
    order.timeline.push({ status: 'Cancelled', at: new Date().toISOString() });
    saveAdminOrders();
    closeModal();
    renderAdminPage();
    toast('Order ' + order.code + ' cancelled.', 'info');
  }

  function adminDeleteOrder(id) {
    state.orders = state.orders.filter(function (o) { return o.id !== id; });
    saveAdminOrders();
    closeModal();
    renderAdminPage();
    toast('Order record deleted.', 'info');
  }

  function adminExportData() {
    var snapshot = {
      exportedAt: new Date().toISOString(),
      users: state.users,
      menu: state.menu,
      orders: read(STORE.orders, []),
      note: 'MUST Cafeteria prototype snapshot from localStorage.'
    };
    var blob = new Blob([JSON.stringify(snapshot, null, 2)], { type: 'application/json' });
    var url = URL.createObjectURL(blob);
    var a = document.createElement('a');
    a.href = url;
    a.download = 'must-cafeteria-db-' + new Date().toISOString().slice(0, 10) + '.json';
    document.body.appendChild(a);
    a.click();
    a.remove();
    setTimeout(function () { URL.revokeObjectURL(url); }, 1000);
    toast('Database snapshot downloaded.', 'success');
  }

  /* --------------------------------- Modals ------------------------------- */
  var lastFocus = null;

  function openModal(html, size) {
    var root = $('#modalRoot');
    clearToasts();
    lastFocus = document.activeElement;
    root.innerHTML = '<div class="modal-backdrop" data-backdrop><div class="modal ' + (size || '') + '" role="dialog" aria-modal="true">' + html + '</div></div>';
    document.body.style.overflow = 'hidden';
    setTimeout(function () {
      var focusable = root.querySelector('input:not([type="hidden"]), button, select, textarea, a[href]');
      if (focusable) focusable.focus();
    }, 40);
  }

  function closeModal() {
    $('#modalRoot').innerHTML = '';
    if (!$('#cartDrawer').classList.contains('is-open')) document.body.style.overflow = '';
    if (lastFocus && typeof lastFocus.focus === 'function') { try { lastFocus.focus(); } catch (err) { /* ignore */ } }
    lastFocus = null;
  }

  /* --------------------------------- Events ------------------------------- */
  function bindEvents() {
    document.addEventListener('click', function (event) {
      var el;

      el = event.target.closest('[data-auth-tab]');
      if (el) { switchAuthTab(el.getAttribute('data-auth-tab')); return; }

      el = event.target.closest('[data-reveal]');
      if (el) {
        var input = document.getElementById(el.getAttribute('data-reveal'));
        if (input) {
          var show = input.type === 'password';
          input.type = show ? 'text' : 'password';
          el.textContent = show ? 'Hide' : 'Show';
        }
        return;
      }

      if (event.target.closest('#demoLogin')) {
        var demo = state.users.filter(function (u) { return u.id === 'usr_demo'; })[0];
        if (demo) enterApp(demo); else toast('Demo account not found. Reset prototype data.', 'error');
        return;
      }

      if (event.target.closest('#adminLogout')) { logout(); return; }

      if (event.target.closest('#adminBackToSite')) {
        var demoStudent = state.users.filter(function (u) { return u.id === 'usr_demo'; })[0];
        if (demoStudent) {
          location.hash = '#/dashboard';
          enterApp(demoStudent);
          toast('Switched to the student view.', 'info');
        }
        return;
      }

      el = event.target.closest('[data-admin-nav]');
      if (el) { event.preventDefault(); navigateAdmin(el.getAttribute('data-admin-nav')); return; }

      el = event.target.closest('[data-admin-filter]');
      if (el) { state.adminOrderFilter = el.getAttribute('data-admin-filter'); renderAdminPage(); return; }

      el = event.target.closest('[data-admin-add-user]');
      if (el) { adminUserModal(); return; }

      el = event.target.closest('[data-admin-edit-user]');
      if (el) { adminUserModal(el.getAttribute('data-admin-edit-user')); return; }

      el = event.target.closest('[data-admin-delete-user]');
      if (el) {
        var delUser = userById(el.getAttribute('data-admin-delete-user'));
        if (delUser) adminConfirm('Delete user', 'Permanently remove ' + delUser.name + ' from the database?',
          'data-confirm-delete-user="' + esc(delUser.id) + '"', 'Delete user');
        return;
      }

      el = event.target.closest('[data-confirm-delete-user]');
      if (el) { adminDeleteUser(el.getAttribute('data-confirm-delete-user')); return; }

      el = event.target.closest('[data-admin-add-meal]');
      if (el) { adminMealModal(); return; }

      el = event.target.closest('[data-admin-edit-meal]');
      if (el) { adminMealModal(el.getAttribute('data-admin-edit-meal')); return; }

      el = event.target.closest('[data-admin-toggle-meal]');
      if (el) { adminToggleMeal(el.getAttribute('data-admin-toggle-meal')); return; }

      el = event.target.closest('[data-admin-delete-meal]');
      if (el) {
        var delMeal = state.menu.filter(function (m) { return m.id === el.getAttribute('data-admin-delete-meal'); })[0];
        if (delMeal) adminConfirm('Delete meal', 'Remove ' + delMeal.name + ' from the menu catalogue?',
          'data-confirm-delete-meal="' + esc(delMeal.id) + '"', 'Delete meal');
        return;
      }

      el = event.target.closest('[data-confirm-delete-meal]');
      if (el) { adminDeleteMeal(el.getAttribute('data-confirm-delete-meal')); return; }

      el = event.target.closest('[data-admin-advance]');
      if (el) { adminAdvanceOrder(el.getAttribute('data-admin-advance')); return; }

      el = event.target.closest('[data-admin-cancel-order]');
      if (el) {
        var cancelOrder = state.orders.filter(function (o) { return o.id === el.getAttribute('data-admin-cancel-order'); })[0];
        if (cancelOrder) adminConfirm('Cancel order', 'Cancel order ' + cancelOrder.code + '? The student will see it as cancelled.',
          'data-confirm-cancel-admin="' + esc(cancelOrder.id) + '"', 'Cancel order');
        return;
      }

      el = event.target.closest('[data-confirm-cancel-admin]');
      if (el) { adminCancelOrder(el.getAttribute('data-confirm-cancel-admin')); return; }

      el = event.target.closest('[data-admin-delete-order]');
      if (el) {
        var delOrder = state.orders.filter(function (o) { return o.id === el.getAttribute('data-admin-delete-order'); })[0];
        if (delOrder) adminConfirm('Delete order', 'Permanently delete order ' + delOrder.code + ' from the database?',
          'data-confirm-delete-order="' + esc(delOrder.id) + '"', 'Delete order');
        return;
      }

      el = event.target.closest('[data-confirm-delete-order]');
      if (el) { adminDeleteOrder(el.getAttribute('data-confirm-delete-order')); return; }

      if (event.target.closest('#adminExport')) { adminExportData(); return; }
      if (event.target.closest('#adminReset')) { resetModal(); return; }

      if (event.target.closest('#forgotLink')) {
        event.preventDefault();
        toast('Password reset is handled by the university help desk in production.', 'info');
        return;
      }

      if (event.target.closest('#logoutSide') || event.target.closest('#logoutProfile')) { logout(); return; }
      if (event.target.closest('#userMenuBtn')) { navigate('profile'); return; }

      if (event.target.closest('#openCartBtn') || event.target.closest('#mobileCartBtn')) { openCart(); return; }
      if (event.target.closest('#closeCartBtn') || event.target.closest('#cartOverlay') || event.target.closest('[data-close-cart]')) { closeCart(); return; }

      el = event.target.closest('[data-add]');
      if (el) { addToCart(el.getAttribute('data-add')); return; }

      el = event.target.closest('[data-qty]');
      if (el) { setQty(el.getAttribute('data-qty'), Number(el.getAttribute('data-delta'))); return; }

      el = event.target.closest('[data-remove]');
      if (el) { removeLine(el.getAttribute('data-remove')); return; }

      el = event.target.closest('[data-cat]');
      if (el) {
        state.category = el.getAttribute('data-cat');
        $$('[data-cat]').forEach(function (b) { b.classList.toggle('is-active', b === el); });
        renderMenuGrid();
        return;
      }

      el = event.target.closest('[data-filter]');
      if (el) { state.orderFilter = el.getAttribute('data-filter'); renderOrdersPage($('#pageContent')); return; }

      el = event.target.closest('[data-order]');
      if (el) { openOrder(el.getAttribute('data-order')); return; }

      el = event.target.closest('[data-reorder]');
      if (el) { reorder(el.getAttribute('data-reorder')); return; }

      el = event.target.closest('[data-advance]');
      if (el) { advanceOrder(el.getAttribute('data-advance')); return; }

      el = event.target.closest('[data-cancel]');
      if (el) { confirmCancel(el.getAttribute('data-cancel')); return; }

      el = event.target.closest('[data-confirm-cancel]');
      if (el) { cancelOrder(el.getAttribute('data-confirm-cancel')); return; }

      el = event.target.closest('#checkoutBtn');
      if (el) { openCheckout(); return; }

      el = event.target.closest('[data-place-order]') || event.target.closest('#placeOrderBtn');
      if (el) { placeOrder(); return; }

      el = event.target.closest('[data-slot]');
      if (el) { setSlot(el.getAttribute('data-slot')); return; }

      el = event.target.closest('[data-pay]');
      if (el) { setPayment(el.getAttribute('data-pay')); return; }

      el = event.target.closest('[data-edit-phone]');
      if (el) { editPhoneModal(); return; }

      el = event.target.closest('[data-change-password]');
      if (el) { changePasswordModal(); return; }

      el = event.target.closest('[data-privacy]');
      if (el) { privacyModal(); return; }

      el = event.target.closest('[data-reset]');
      if (el) { resetModal(); return; }

      el = event.target.closest('[data-confirm-reset]');
      if (el) { resetData(); return; }

      el = event.target.closest('[data-switch]');
      if (el) { toggleSetting(el.getAttribute('data-switch')); return; }

      if (event.target.closest('[data-close-modal]')) {
        var goMenu = event.target.closest('[data-go-menu]');
        closeModal();
        if (goMenu) navigate('menu');
        return;
      }

      if (event.target.classList && event.target.classList.contains('modal-backdrop')) { closeModal(); return; }
    });

    document.addEventListener('submit', function (event) {
      var form = event.target;
      if (form.id === 'loginForm') {
        event.preventDefault();
        clearFieldErrors('#loginForm');
        var check = C.validateLogin({ identifier: form.elements.identifier.value, password: form.elements.password.value });
        if (!check.valid) { showFieldErrors('#loginForm', check.errors); return; }
        var result = login(form.elements.identifier.value, form.elements.password.value);
        if (!result.ok) { showFieldErrors('#loginForm', result.errors); toast('Sign-in failed. Check your details.', 'error'); return; }
        form.reset();
        if (result.user.role === 'admin') state.adminRoute = 'overview';
        enterApp(result.user);
        return;
      }

      if (form.id === 'registerForm') {
        event.preventDefault();
        clearFieldErrors('#registerForm');
        var data = {
          name: form.elements.name.value,
          regNo: form.elements.regNo.value,
          email: form.elements.email.value,
          phone: form.elements.phone.value,
          password: form.elements.password.value,
          confirmPassword: form.elements.confirmPassword.value
        };
        var valid = C.validateRegistration(data);
        if (!valid.valid) { showFieldErrors('#registerForm', valid.errors); return; }
        var reg = data.regNo.trim().toUpperCase();
        var email = data.email.trim();
        if (state.users.some(function (u) { return u.regNo.toUpperCase() === reg; })) {
          showFieldErrors('#registerForm', { regNo: 'An account with this registration number already exists.' }); return;
        }
        if (state.users.some(function (u) { return u.email.toLowerCase() === email.toLowerCase(); })) {
          showFieldErrors('#registerForm', { email: 'An account with this email already exists.' }); return;
        }
        var user = {
          id: uid('usr'), name: data.name.trim(), regNo: reg, email: email,
          phone: C.normalisePhone(data.phone), passwordHash: digest(data.password),
          createdAt: new Date().toISOString(),
          prefs: { orderUpdates: true, smsReceipts: true, emailReceipts: false }
        };
        state.users.push(user);
        write(STORE.users, state.users);
        form.reset();
        toast('Account created. Welcome to MUST Cafeteria!');
        enterApp(user);
        return;
      }

      if (form.id === 'adminUserForm') {
        event.preventDefault();
        var name = form.elements.name.value.trim();
        var regNo = form.elements.regNo.value.trim().toUpperCase();
        var email = form.elements.email.value.trim();
        var phone = form.elements.phone.value.trim();
        var role = form.elements.role.value;
        var password = form.elements.password ? form.elements.password.value : '';
        if (!name || !regNo || !email) { toast('Name, registration number and email are required.', 'error'); return; }
        if (!state.adminEditId && password.length < 8) { toast('Password must be at least 8 characters.', 'error'); return; }
        var takenReg = state.users.some(function (u) {
          return u.regNo.toUpperCase() === regNo && u.id !== state.adminEditId;
        });
        var takenEmail = state.users.some(function (u) {
          return u.email.toLowerCase() === email.toLowerCase() && u.id !== state.adminEditId;
        });
        if (takenReg) { toast('That registration number is already in use.', 'error'); return; }
        if (takenEmail) { toast('That email address is already in use.', 'error'); return; }
        if (state.adminEditId) {
          var editUser = userById(state.adminEditId);
          if (editUser) {
            editUser.name = name;
            editUser.regNo = regNo;
            editUser.email = email;
            editUser.phone = phone;
            editUser.role = role;
            if (editUser.id === 'usr_admin') editUser.role = 'admin';
          }
        } else {
          state.users.push({
            id: uid('usr'), name: name, regNo: regNo, email: email, phone: phone,
            passwordHash: digest(password), role: role, createdAt: new Date().toISOString(),
            prefs: { orderUpdates: true, smsReceipts: true, emailReceipts: false }
          });
        }
        saveUsers();
        closeModal();
        renderAdminPage();
        toast(state.adminEditId ? 'User record updated.' : 'User added to the database.', 'success');
        state.adminEditId = null;
        return;
      }

      if (form.id === 'adminMealForm') {
        event.preventDefault();
        var mealName = form.elements.name.value.trim();
        var mealId = form.elements.id.value.trim().toLowerCase();
        var price = Number(form.elements.price.value);
        var prep = Number(form.elements.prepMins.value);
        if (!mealName) { toast('Meal name is required.', 'error'); return; }
        if (!mealId) mealId = mealName.toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/^-|-$/g, '');
        if (!Number.isFinite(price) || price <= 0) { toast('Enter a valid price greater than zero.', 'error'); return; }
        if (!Number.isFinite(prep) || prep < 0) { toast('Enter a valid preparation time.', 'error'); return; }
        var duplicate = state.menu.some(function (m) { return m.id === mealId && m.id !== state.adminEditId; });
        if (duplicate) { toast('A meal with that ID already exists.', 'error'); return; }
        var record = {
          id: mealId,
          name: mealName,
          category: form.elements.category.value,
          price: price,
          prepMins: prep,
          emoji: form.elements.emoji.value.trim() || '🍲',
          tone: form.elements.tone.value.trim() || 'forest',
          description: form.elements.description.value.trim(),
          tags: form.elements.tags.value.split(',').map(function (t) { return t.trim(); }).filter(Boolean),
          available: form.elements.available.value === 'true',
          popular: form.elements.popular.value === 'true'
        };
        if (state.adminEditId) {
          state.menu.forEach(function (m, i) { if (m.id === state.adminEditId) state.menu[i] = record; });
        } else {
          state.menu.push(record);
        }
        saveMenu();
        closeModal();
        renderAdminPage();
        toast(state.adminEditId ? 'Meal updated.' : 'Meal added to the catalogue.', 'success');
        state.adminEditId = null;
        return;
      }

      if (form.id === 'editPhoneForm') { event.preventDefault(); savePhone(form); return; }
      if (form.id === 'changePasswordForm') { event.preventDefault(); savePassword(form); return; }
    });

    document.addEventListener('input', function (event) {
      if (event.target.id === 'adminSearch') {
        state.adminSearch = event.target.value;
        if (state.user && isAdmin(state.user)) renderAdminPage();
        return;
      }
      if (event.target.id === 'globalSearch') {
        state.search = event.target.value;
        if (state.route !== 'menu') {
          state.route = 'menu';
          location.hash = '#/menu';
          renderPage();
        } else {
          renderMenuGrid();
        }
      }
    });

    window.addEventListener('hashchange', function () {
      if (!state.user) return;
      var parts = location.hash.replace(/^#\/?/, '').split('/');
      var route = parts[0] || 'dashboard';
      if (route === 'admin') {
        if (!isAdmin(state.user)) { showAuth(); return; }
        state.adminRoute = parts[1] || 'overview';
        renderAdminPage();
        $$('[data-admin-nav]').forEach(function (el) {
          el.classList.toggle('is-active', el.getAttribute('data-admin-nav') === state.adminRoute);
        });
        return;
      }
      if (isAdmin(state.user)) { navigateAdmin('overview'); return; }
      state.route = route;
      renderPage();
    });

    document.addEventListener('keydown', function (event) {
      if (event.key === 'Escape') {
        if ($('#modalRoot').firstChild) closeModal();
        else if ($('#cartDrawer').classList.contains('is-open')) closeCart();
      }
    });
  }

  /* ---------------------------------- Init -------------------------------- */
  function init() {
    seed();
    bindEvents();
    var session = read(STORE.session, null);
    var user = session && state.users.filter(function (u) { return u.id === session.userId; })[0];
    if (user) {
      var hashParts = location.hash.replace(/^#\/?/, '').split('/');
      if (isAdmin(user) && hashParts[0] === 'admin') state.adminRoute = hashParts[1] || 'overview';
      enterApp(user);
    } else {
      showAuth();
      var hash = location.hash.replace(/^#\/?/, '');
      if (hash && hash !== 'login') history.replaceState(null, '', location.pathname);
    }
    renderCart();
  }

  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', init);
  else init();


})();
