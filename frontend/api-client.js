/*
 * Cafeteria API client: one file the frontend can drop into any page.
 *
 *   <script src="api-client.js"></script>
 *   <script>
 *     const api = CafeteriaAPI.create({ baseUrl: "http://127.0.0.1:8000/api" });
 *     const { user } = await api.auth.login("jane@example.com", "her-password");
 *     const menu = await api.menu.get();            // today's menu
 *   </script>
 *
 * What it does for you:
 *   - keeps the login tokens in localStorage, so a page refresh does not log the person out
 *   - adds the Authorization header to every call
 *   - when the 30-minute access token has expired, gets a new one and repeats the call.
 *     Several calls that fail at the same moment share ONE refresh (the server retires each
 *     refresh token after use, so two refreshes at once would log the person out).
 *   - turns every failed call into an ApiError with a message you can show to the person
 *
 * Money arrives as text, like "350.00". Show it as it is, or use CafeteriaAPI.formatKES().
 */
(function (global) {
  "use strict";

  const STORAGE_KEY = "cafeteria.auth";
  const DEFAULT_BASE_URL = "http://127.0.0.1:8000/api";

  /** A failed API call. */
  class ApiError extends Error {
    constructor(status, body) {
      super(ApiError.messageFrom(status, body));
      this.name = "ApiError";
      this.status = status; // 0 means the server could not be reached at all
      this.body = body; // the server's JSON reply, if any
      this.fields = ApiError.fieldsFrom(body); // { phone_number: "...", ... } for forms
    }

    static messageFrom(status, body) {
      if (status === 0) return "Could not reach the server. Check your connection and try again.";
      if (body && typeof body.detail === "string") return body.detail;
      const fields = ApiError.fieldsFrom(body);
      const first = Object.values(fields)[0];
      if (first) return first;
      if (status >= 500) return "Something went wrong on the server. Please try again.";
      return "The request could not be completed.";
    }

    /** Turns {"phone_number": ["Bad number."]} into {phone_number: "Bad number."} */
    static fieldsFrom(body) {
      const out = {};
      if (!body || typeof body !== "object" || Array.isArray(body)) return out;
      for (const [key, value] of Object.entries(body)) {
        if (key === "detail") continue;
        const text = Array.isArray(value) ? value.filter((v) => typeof v === "string")[0] : value;
        if (typeof text === "string") out[key] = text;
      }
      return out;
    }
  }

  function create(options = {}) {
    const baseUrl = (options.baseUrl || DEFAULT_BASE_URL).replace(/\/+$/, "");
    const storage = options.storage !== undefined ? options.storage : safeStorage();
    const fetchFn = options.fetch || ((...args) => global.fetch(...args));
    const onLogout = options.onLogout || function () {};

    let session = load(); // { access, refresh, user } or null
    let refreshing = null; // the one refresh in progress, shared by every waiting call

    // ------------------------------------------------------------------ storage
    function safeStorage() {
      try {
        return global.localStorage;
      } catch (e) {
        return null; // private windows can refuse storage; the client then keeps tokens in memory only
      }
    }
    function load() {
      try {
        return JSON.parse(storage.getItem(STORAGE_KEY)) || null;
      } catch (e) {
        return null;
      }
    }
    function save(next) {
      session = next;
      try {
        if (next) storage.setItem(STORAGE_KEY, JSON.stringify(next));
        else storage.removeItem(STORAGE_KEY);
      } catch (e) {
        /* keep working in memory */
      }
    }

    // ------------------------------------------------------------------ the one function every call goes through
    function buildUrl(path, query) {
      const params = new URLSearchParams();
      for (const [key, value] of Object.entries(query || {})) {
        if (value !== undefined && value !== null && value !== "") params.append(key, value);
      }
      const text = params.toString();
      return `${baseUrl}${path}${text ? "?" + text : ""}`;
    }

    async function send(method, path, { body, query, auth = true, form = null } = {}) {
      const headers = { Accept: "application/json" };
      let payload;
      if (form) {
        payload = form; // FormData: the browser sets the content type (used for meal images)
      } else if (body !== undefined) {
        headers["Content-Type"] = "application/json";
        payload = JSON.stringify(body);
      }
      if (auth && session && session.access) headers.Authorization = `Bearer ${session.access}`;

      let response;
      try {
        response = await fetchFn(buildUrl(path, query), { method, headers, body: payload });
      } catch (e) {
        throw new ApiError(0, null);
      }
      let data = null;
      if (response.status !== 204) {
        try {
          data = await response.json();
        } catch (e) {
          data = null;
        }
      }
      return { status: response.status, ok: response.ok, data };
    }

    async function refreshTokens() {
      if (!session || !session.refresh) throw new ApiError(401, { detail: "Please log in again." });
      if (!refreshing) {
        refreshing = (async () => {
          const result = await send("POST", "/auth/token/refresh/", { body: { refresh: session.refresh }, auth: false });
          if (!result.ok) {
            save(null);
            onLogout();
            throw new ApiError(401, { detail: "Your session has ended. Please log in again." });
          }
          // The server hands back a NEW refresh token each time (the old one is retired).
          save({ ...session, access: result.data.access, refresh: result.data.refresh || session.refresh });
        })().finally(() => {
          refreshing = null;
        });
      }
      return refreshing;
    }

    async function request(method, path, options = {}) {
      let result = await send(method, path, options);
      if (result.status === 401 && options.auth !== false && session && session.refresh) {
        await refreshTokens();
        result = await send(method, path, options);
      }
      if (!result.ok) throw new ApiError(result.status, result.data);
      return result.data;
    }

    const get = (path, query) => request("GET", path, { query });
    const post = (path, body) => request("POST", path, { body: body === undefined ? {} : body });
    const patch = (path, body) => request("PATCH", path, { body });

    // ------------------------------------------------------------------ the API, grouped like the docs
    const auth = {
      isLoggedIn: () => !!(session && session.access),
      currentUser: () => (session ? session.user : null),
      async register({ email, password, first_name, last_name, phone_number, student_number }) {
        const data = await request("POST", "/auth/register/", {
          auth: false,
          body: { email, password, first_name, last_name, phone_number, student_number },
        });
        save({ access: data.access, refresh: data.refresh, user: data.user });
        return data;
      },
      async login(email, password) {
        const data = await request("POST", "/auth/login/", { auth: false, body: { email, password } });
        save({ access: data.access, refresh: data.refresh, user: data.user });
        return data; // data.user.role is STUDENT, STAFF or MANAGER: use it to choose the screen
      },
      async logout() {
        const refresh = session && session.refresh;
        save(null);
        if (refresh) {
          try {
            await request("POST", "/auth/logout/", { auth: false, body: { refresh } });
          } catch (e) {
            /* already logged out locally; nothing more to do */
          }
        }
      },
      async me() {
        const user = await get("/auth/me/");
        if (session) save({ ...session, user });
        return user;
      },
      async updateMe(changes) {
        const user = await patch("/auth/me/", changes); // first_name, last_name, phone_number
        if (session) save({ ...session, user });
        return user;
      },
    };

    const menu = {
      get: (date) => get("/menu/", { date }), // { date, items: [...] }
    };

    const orders = {
      list: (filters) => get("/orders/", filters), // { status, date, page }
      get: (id) => get(`/orders/${id}/`),
      /** items: [{ meal: 3, quantity: 2 }, ...] */
      create: ({ items, for_date, note }) => post("/orders/", { items, for_date, note }),
      setStatus: (id, status, note) => post(`/orders/${id}/status/`, { status, note }),
      cancel: (id) => post(`/orders/${id}/status/`, { status: "CANCELLED" }),
    };

    const payments = {
      /** method: "MPESA" or "CARD". phone_number is optional (the profile number is used). */
      start: (orderId, method, phone_number) => post(`/orders/${orderId}/pay/`, { method, phone_number }),
      get: (id) => get(`/payments/${id}/`),
      list: (filters) => get("/payments/", filters),
      /** Ask the server to check with the provider right now (use it when the student returns from the card page). */
      verify: (id) => post(`/payments/${id}/verify/`),
      /**
       * Wait until a payment is no longer PENDING. Resolves with the final payment object.
       * onUpdate(payment) is called after every check, so you can show the message.
       */
      async waitUntilDone(id, { intervalMs = 3000, timeoutMs = 190000, verifyEveryMs = 0, onUpdate } = {}) {
        const started = Date.now();
        let lastVerify = started;
        for (;;) {
          let payment;
          if (verifyEveryMs && Date.now() - lastVerify >= verifyEveryMs) {
            lastVerify = Date.now();
            payment = await payments.verify(id);
          } else {
            payment = await payments.get(id);
          }
          if (onUpdate) onUpdate(payment);
          if (payment.status !== "PENDING") return payment;
          if (Date.now() - started > timeoutMs) return payment; // still pending: tell the person to check their orders
          await new Promise((resolve) => setTimeout(resolve, intervalMs));
        }
      },
    };

    const staff = {
      queue: (date) => get("/staff/queue/", { date }),
      prepList: (date) => get("/staff/prep-list/", { date }),
      lookup: (reference) => get("/staff/lookup/", { reference }),
    };

    const manager = {
      attentionPayments: (page) => get("/manager/payments/attention/", { page }),
      resolvePayment: (id, note) => post(`/manager/payments/${id}/resolve/`, { note }),
      report: (from, to) => get("/manager/reports/summary/", { from, to }),
      users: {
        list: (filters) => get("/manager/users/", filters), // { role, active, q, page }
        get: (id) => get(`/manager/users/${id}/`),
        createStaff: (data) => post("/manager/users/", data),
        update: (id, changes) => patch(`/manager/users/${id}/`, changes), // { is_active } or { role }
      },
      meals: {
        list: (page) => get("/meals/", { page }),
        get: (id) => get(`/meals/${id}/`),
        create: (data) => post("/meals/", data),
        update: (id, changes) => patch(`/meals/${id}/`, changes),
        /** formData: a FormData holding name, description, price, is_active and an image file. */
        createWithImage: (formData) => request("POST", "/meals/", { form: formData }),
        updateWithImage: (id, formData) => request("PATCH", `/meals/${id}/`, { form: formData }),
      },
      availability: {
        list: (filters) => get("/availability/", filters), // { date, meal, page }
        create: (data) => post("/availability/", data), // { meal, date, daily_quantity, is_available }
        update: (id, changes) => patch(`/availability/${id}/`, changes),
      },
    };

    return { auth, menu, orders, payments, staff, manager, health: () => get("/health/") };
  }

  function formatKES(amount) {
    const number = Number(amount);
    if (Number.isNaN(number)) return String(amount);
    return "KES " + number.toLocaleString("en-KE", { maximumFractionDigits: 0 });
  }

  global.CafeteriaAPI = { create, ApiError, formatKES };
})(typeof window !== "undefined" ? window : globalThis);
