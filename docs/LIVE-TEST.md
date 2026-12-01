# Live test: real M-Pesa sandbox and card test payments

The automated tests (`python manage.py test`) use fake providers. This guide is the one-time check with the real sandboxes. **No real money moves.** Do it on your own computer.

**Your secret keys go only in the `.env` file. Never paste them into chat, a document, a screenshot, or git.** Check that `.env` is listed in `.gitignore`.

## Part 0. A public address for the callbacks

Safaricom and Paystack must reach your computer from the internet, so you need a tunnel to port 8000.

**Option A: ngrok.** Make a free account at ngrok.com, install it, copy your authtoken from their dashboard, then:
```
ngrok config add-authtoken <your-token>
ngrok http 8000
```
It prints an address like `https://abc123.ngrok-free.app`. Keep this window open. The address changes every time you restart ngrok unless you reserve a free domain.

**If Windows blocks ngrok.exe** (the same Application Control message you saw with `pip.exe`), use the SSH tunnel Windows already has:
```
ssh -R 80:localhost:8000 nokey@localhost.run
```
It prints an `https://....lhr.life` address. Use that address wherever this guide says "your tunnel address".

Whatever you use, the address must start with `https://`.

## Part 1. M-Pesa (Safaricom Daraja sandbox)

### 1.1 What you collect (all from developer.safaricom.co.ke)

1. Create an account and log in.
2. **My Apps**, then **Add a new app**. Tick **Lipa Na M-Pesa Sandbox**. Open the app and copy the **Consumer Key** and **Consumer Secret**.
3. In the portal go to **APIs**, then **M-Pesa Express** (Lipa Na M-Pesa Online), then **Simulate**. It shows the test **Business Shortcode** (normally `174379`) and the test **Passkey**. Copy the passkey from there.

### 1.2 Put them in `.env`

Open `.env` in VS Code and add these lines (replace each `...`). Generate the secret by running `python -c "import secrets; print(secrets.token_urlsafe(32))"` and pasting its output.
```
DARAJA_ENVIRONMENT=sandbox
DARAJA_CONSUMER_KEY=...
DARAJA_CONSUMER_SECRET=...
DARAJA_SHORTCODE=174379
DARAJA_PASSKEY=...
DARAJA_CALLBACK_BASE_URL=https://your-tunnel-address
DARAJA_CALLBACK_SECRET=...paste the generated secret...
```
No quotes, no spaces around `=`, and no `/` at the end of the address. Then add the tunnel's host name (without `https://`) to the hosts line:
```
DJANGO_ALLOWED_HOSTS=127.0.0.1,localhost,abc123.ngrok-free.app
```

### 1.3 Start everything (three terminals, each with the venv active)

```
python manage.py runserver
python manage.py expire_orders --loop 60
python manage.py expire_payments --loop 30
```
Check the tunnel: open `https://your-tunnel-address/api/health/` in a browser. You should see `{"status":"ok", ...}`. (ngrok may show a one-time "Visit site" warning page: click through it.)

### 1.4 Make a test order and pay

Use a **test student account** you made for this, not a real password. Run in PowerShell (replace the email, password and phone):
```
$base = "http://127.0.0.1:8000/api"
$login = Invoke-RestMethod -Method Post -Uri "$base/auth/login/" -ContentType "application/json" -Body (@{email="student@example.com"; password="THE-TEST-PASSWORD"} | ConvertTo-Json)
$h = @{Authorization = "Bearer $($login.access)"}
Invoke-RestMethod -Uri "$base/menu/"
```
You need a meal on today's menu (add one in the admin site or with the manager endpoints first). Then, using a `meal_id` from that list:
```
$order = Invoke-RestMethod -Method Post -Uri "$base/orders/" -Headers $h -ContentType "application/json" -Body (@{items=@(@{meal=1; quantity=1})} | ConvertTo-Json -Depth 4)
$order.reference; $order.total_amount
$pay = Invoke-RestMethod -Method Post -Uri "$base/orders/$($order.id)/pay/" -Headers $h -ContentType "application/json" -Body (@{method="MPESA"; phone_number="2547XXXXXXXX"} | ConvertTo-Json)
$pay.message
```
In the sandbox, a prompt may appear on the phone number you used (enter your real M-Pesa PIN: no money is taken), or Safaricom may complete the test without one. Either way the result is posted to your callback.

### 1.5 What success looks like

Within about 10 seconds:
```
Invoke-RestMethod -Uri "$base/payments/$($pay.id)/" -Headers $h
Invoke-RestMethod -Uri "$base/orders/$($order.id)/" -Headers $h
```
The payment `status` is `SUCCESS` with a `provider_receipt`, and the order `status` is `PAID`. In the `runserver` terminal you should see `M-Pesa callback handled: APPLIED`.

### 1.6 If it does not work

| You see | Meaning and fix |
|---|---|
| `503` when paying | Something in the `DARAJA_*` lines is missing, or the address does not start with `https://`, or the secret is under 16 characters. Restart `runserver` after editing `.env`. |
| `502` when paying | Safaricom refused. Check the Consumer Key and Secret, the shortcode and the passkey. The reason is in the `runserver` terminal and in the admin site under Payment transactions. |
| Payment stays `PENDING`, nothing in the terminal | The callback is not reaching you. Is the tunnel running? Is its host in `DJANGO_ALLOWED_HOSTS`? Does `https://your-tunnel/api/health/` load? |
| Terminal shows `404` on the callback | The secret in the address differs from `DARAJA_CALLBACK_SECRET`. Restart `runserver` after changing `.env`. |
| `TIMEOUT` after 3 minutes | No callback arrived and the sandbox query could not confirm it. Same fixes as above. |

## Part 2. Card (Paystack test mode)

### 2.1 What you collect

1. Make a Paystack account (paystack.com), choose Kenya, and stay in **Test mode**.
2. Settings, then **API Keys & Webhooks**. Copy the **Test Secret Key** (starts with `sk_test_`).
3. On the same page set the **Test Webhook URL** to `https://your-tunnel-address/api/payments/card/webhook/` and save.

### 2.2 Put them in `.env`
```
PAYSTACK_SECRET_KEY=sk_test_...
PAYSTACK_CURRENCY=KES
PAYSTACK_RETURN_URL=http://127.0.0.1:5500/payment-result.html
```
`PAYSTACK_RETURN_URL` is the page Member 1 builds where the student lands after paying. Until it exists, leave the line out and Paystack shows its own "payment complete" page. Restart `runserver`.

### 2.3 Pay by card

Make an order as in 1.4, then:
```
$pay = Invoke-RestMethod -Method Post -Uri "$base/orders/$($order.id)/pay/" -Headers $h -ContentType "application/json" -Body (@{method="CARD"} | ConvertTo-Json)
$pay.checkout_url
```
Open `checkout_url` in your browser. Paystack's test card for Kenya is **4084 0840 8408 4081**, CVV **408**, any future expiry date. If the page asks for a PIN or OTP, use the test values that Paystack's page shows in test mode.

### 2.4 What success looks like

Right after paying: `Invoke-RestMethod -Method Post -Uri "$base/payments/$($pay.id)/verify/" -Headers $h` shows `SUCCESS`, and the order is `PAID`. With the webhook set, it also happens by itself within seconds (the terminal shows `Card webhook handled`).

## Part 3. When you are done

* Stop the tunnel and the three terminals.
* The tunnel address in `.env` is now dead. That is fine; the next test uses a new one.
* Production (Phase 14) uses different keys and `DARAJA_ENVIRONMENT=production`. Never reuse the sandbox keys there.
