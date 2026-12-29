# Setup

Steps that need your own accounts. Start part 1 today: Meta's reviews are the slowest
part of the whole plan.

## 0. First test: echo with Meta's test number

This checks the WhatsApp wiring before any Google setup. The bot answers every
1:1 message with `Echo: <what you sent>`. It needs four values, all from your Meta app
at developers.facebook.com. **Don't paste any of them into chat**; they go in a `.env`
file on your computer (gitignored) or in Secret Manager.

| Variable | Where to find it |
| --- | --- |
| `WHATSAPP_PHONE_NUMBER_ID` | WhatsApp > API Setup, under the test number ("Phone number ID", not the number itself) |
| `WHATSAPP_ACCESS_TOKEN` | WhatsApp > API Setup > "Generate access token". This one expires in about 24 hours; the permanent one comes from a system user (step 1.6 below) |
| `WHATSAPP_APP_SECRET` | App settings > Basic > App secret > Show |
| `WHATSAPP_VERIFY_TOKEN` | You make this up: any random string, e.g. `openssl rand -hex 16`. You type the same value into Meta in step 4 |

1. In API Setup, add your phone under **To** as a test recipient and confirm the code.
   The test number can only message numbers on this list (up to 5).
2. Run the app somewhere Meta can reach over HTTPS. Pick one:
   - **On your laptop:** `cp .env.example .env`, fill the four values, set
     `ECHO_MODE=true`, then `uv sync && uv run uvicorn app.main:app --port 8080`.
     In a second terminal, `cloudflared tunnel --url http://localhost:8080` (or
     `ngrok http 8080`) and copy the `https://...` URL it prints.
   - **On Cloud Run:** do sections 2 to 4 below with just the four WhatsApp secrets
     and `--set-env-vars "WHATSAPP_PHONE_NUMBER_ID=...,ECHO_MODE=true"`, then copy the
     service URL.
3. Check it's up: `https://<url>/health` should say `ok`. (On Cloud Run use `/health`:
   Google's front end answers `/healthz` itself with a 404.)
4. In the Meta app, WhatsApp > Configuration > Webhook > Edit: callback URL
   `https://<url>/webhook`, verify token = your `WHATSAPP_VERIFY_TOKEN`. Click
   **Verify and save**, then under Webhook fields **Subscribe** to `messages`.
5. Subscribe your WhatsApp Business Account (WABA) to the app. Without this the
   webhook verifies fine but no messages ever arrive. The WABA ID is on API Setup,
   next to the phone number ID:

   ```sh
   curl -X POST "https://graph.facebook.com/v23.0/<WABA_ID>/subscribed_apps" \
     -H "Authorization: Bearer $WHATSAPP_ACCESS_TOKEN"
   ```

   It should answer `{"success":true}`. Check with a `GET` on the same URL.
6. From your phone, send "hi" to the test number. You should get `Echo: hi` back.

If nothing comes back, the app logs say why without logging any message text. Look
for `send_failed` and its `error_code`:

- `190`: the access token expired. Generate a new one and restart.
- `131030`: your phone isn't on the test recipient list (step 1).
- `http_status: 0`: the app couldn't reach Meta at all (network).
- No `webhook_received` line at all: the WABA isn't subscribed to the app (step 5),
  the webhook isn't subscribed to `messages`, or the URL is wrong. `webhook_bad_signature` means the app secret doesn't match.

Turn `ECHO_MODE` off once Google is connected (next section).

## 0b. File documents from your laptop

Keeps the same laptop + tunnel setup as the echo test. About 15 minutes.

1. In [Google Cloud console](https://console.cloud.google.com), create a project and
   enable the **Google Drive API** and **Google Sheets API** (APIs & Services > Library).
2. **OAuth consent screen**: External, publishing status **Testing**. Add the Google
   account that should own the family's documents as a **test user**. Add only the
   scope `.../auth/drive.file`.
3. **Credentials > Create credentials > OAuth client ID**, type **Web application**.
   Authorized redirect URI: `http://localhost:8080/oauth/callback`. Google allows
   plain `http` for localhost, so the tunnel isn't involved here.
4. Get a Claude API key at [console.anthropic.com](https://console.anthropic.com)
   (Settings > API keys). Claude Haiku reads each document to fill in the Index row;
   the file is sent to the Claude API for that one request.
5. In `.env`:

   ```sh
   ECHO_MODE=false
   GOOGLE_CLIENT_ID=...
   GOOGLE_CLIENT_SECRET=...
   ANTHROPIC_API_KEY=...
   ADMIN_CONNECT_KEY=<any random string>
   PUBLIC_BASE_URL=http://localhost:8080
   STATE_BACKEND=file   # keeps the Drive link across restarts in .vault-state.json (gitignored)
   ```

6. Restart the app, then open `http://localhost:8080/connect?key=<ADMIN_CONNECT_KEY>`
   in your browser and sign in with that Google account. Google warns that the app
   isn't verified; that's expected in Testing mode (Advanced > continue).
   The app creates a **Family Vault** folder and a **Family Index** Sheet in that
   account's My Drive. It can't see anything else in your Drive.
7. Open the Family Index, go to the **Members** tab, and add a row per person:
   name, WhatsApp number with country code (e.g. `+91 98xxx xxxxx`), role, language.
   Use the same numbers you added as test recipients in Meta.
8. Forward a PDF or a photo of a document to the test number. Within a few seconds you
   should get "Filed: <title>, <person>", the file in `Family Vault/<person>/`, and
   new rows in the Documents and Dates tabs marked `pending`.

If it says "Sorry, I couldn't file that", look for `intake_failed` in the logs: its
`error_type` names what broke (for example `RefreshError` means the Google sign-in
expired: open `/connect` again).

## 1. Meta and WhatsApp (start now)

1. Create a Meta Business portfolio at business.facebook.com.
2. At developers.facebook.com, create an app of type **Business** and add the
   **WhatsApp** product. You get a free test number straight away.
3. Under WhatsApp > API Setup, add up to 5 family numbers as test recipients
   (each person confirms a code). That is enough for the whole alpha.
4. Start **Business verification** in Business settings > Security Center. Meta asks
   for proof of a business (registration document, address, website or domain).
   If you don't have a registered business yet, tell me: it decides how we get a
   real number and the green tick.
5. Once verified: register a real phone number in WhatsApp Manager, get its display
   name approved, turn on two-step verification, then request **Official Business
   Account** status on that number. This is what unlocks the family group chat.
6. Create a **system user** in Business settings, give it the app and the WhatsApp
   account, and generate a permanent token with `whatsapp_business_messaging` and
   `whatsapp_business_management`. This is `WHATSAPP_ACCESS_TOKEN`.
7. Note the **App secret** (App settings > Basic) and the **Phone number ID**
   (WhatsApp > API Setup).

## 2. Google Cloud

```sh
# Install: brew install --cask google-cloud-sdk, or curl https://sdk.cloud.google.com | bash
gcloud auth login
gcloud projects create parent-helper-alpha   # the alpha runs in parent-helper-516820
gcloud config set project parent-helper-alpha
# The project needs an open billing account linked (Billing > My projects > Change billing).
gcloud billing projects describe parent-helper-alpha   # billingEnabled: true
gcloud services enable run.googleapis.com cloudbuild.googleapis.com \
  artifactregistry.googleapis.com secretmanager.googleapis.com \
  cloudscheduler.googleapis.com cloudtasks.googleapis.com drive.googleapis.com sheets.googleapis.com
```

1. OAuth consent screen: **External**, publishing status **Testing**, add your Google
   account as a test user, and add only the scope `.../auth/drive.file`.
2. Credentials > Create OAuth client ID > **Web application**. Add the redirect URI
   `https://<your Cloud Run URL>/oauth/callback` after the first deploy.

## 3. Secrets

```sh
# For the echo test only the three whatsapp-* secrets are needed.
for s in whatsapp-verify-token whatsapp-app-secret whatsapp-access-token \
         google-client-secret admin-connect-key anthropic-api-key; do
  gcloud secrets create "$s" --replication-policy=automatic
done
printf '%s' 'the-value' | gcloud secrets versions add whatsapp-app-secret --data-file=-
# ...repeat for each secret. Pick random strings for the verify token and admin key.

gcloud secrets create family-vault-state --replication-policy=automatic
# Already linked Drive on your laptop? Carry the link over instead of reconnecting:
gcloud secrets versions add family-vault-state --data-file=.vault-state.json
```

Give the Cloud Run service account access (the default compute account unless you
made your own):

```sh
SA="$(gcloud projects describe parent-helper-alpha --format='value(projectNumber)')-compute@developer.gserviceaccount.com"
gcloud projects add-iam-policy-binding parent-helper-alpha \
  --member="serviceAccount:$SA" --role=roles/secretmanager.secretAccessor
gcloud secrets add-iam-policy-binding family-vault-state \
  --member="serviceAccount:$SA" --role=roles/secretmanager.secretVersionAdder
# Deploying with --source builds as this account too:
for role in roles/cloudbuild.builds.builder roles/run.builder; do
  gcloud projects add-iam-policy-binding parent-helper-alpha --member="serviceAccount:$SA" --role=$role
done
```

### The file queue

Photos and documents wait in a Cloud Tasks queue until they're filed, so a crash or a
big batch can't lose them. Two at a time also stays under Google Sheets' limit of
60 writes a minute. The first million tasks a month are free.

```sh
gcloud tasks queues create parent-helper-files --location asia-south1 \
  --max-concurrent-dispatches 2 --max-attempts 5 --min-backoff 10s --max-backoff 300s
gcloud tasks queues add-iam-policy-binding parent-helper-files --location asia-south1 \
  --member="serviceAccount:$SA" --role=roles/cloudtasks.enqueuer
```

## 4. Deploy

`--no-cpu-throttling` matters: the app answers Meta first and finishes the work
afterwards, which needs the CPU to stay on after the response.

```sh
gcloud run deploy parent-helper --source . --region asia-south1 \
  --allow-unauthenticated --no-cpu-throttling --min-instances 0 --max-instances 2 \
  --memory 1Gi \
  --set-env-vars "WHATSAPP_PHONE_NUMBER_ID=...,GOOGLE_CLIENT_ID=...,PUBLIC_BASE_URL=https://...,GCP_PROJECT=parent-helper-alpha,STATE_BACKEND=secret-manager,ECHO_MODE=false,FILE_QUEUE=projects/parent-helper-alpha/locations/asia-south1/queues/parent-helper-files" \
  --set-secrets "WHATSAPP_VERIFY_TOKEN=whatsapp-verify-token:latest,WHATSAPP_APP_SECRET=whatsapp-app-secret:latest,WHATSAPP_ACCESS_TOKEN=whatsapp-access-token:latest,GOOGLE_CLIENT_SECRET=google-client-secret:latest,ADMIN_CONNECT_KEY=admin-connect-key:latest,ANTHROPIC_API_KEY=anthropic-api-key:latest"
```

Without `FILE_QUEUE` the bot still works, but files are handled in memory and a crash
loses them. To turn the queue on for a service that's already running, deploy with
`--memory 1Gi --update-env-vars FILE_QUEUE=projects/<project>/locations/asia-south1/queues/parent-helper-files`.

`PUBLIC_BASE_URL` is the service URL that the first deploy prints; set it once with
`gcloud run services update parent-helper --region asia-south1 --update-env-vars PUBLIC_BASE_URL=https://...`.

Use the permanent system-user token (step 1.6) for `whatsapp-access-token`: the 24-hour
test token stops the bot every day. To rotate it, add a new secret version and run the
same `services update` so a new revision reads it.

## 5. Connect everything

1. In the Meta app, WhatsApp > Configuration: callback URL `https://<url>/webhook`,
   verify token = your `whatsapp-verify-token`, subscribe to the **messages** field.
2. Skip this if you carried `.vault-state.json` over in section 3. Otherwise add
   `https://<url>/oauth/callback` as a redirect URI on the OAuth client, then open
   `https://<url>/connect?key=<admin-connect-key>` and sign in with Google.
   This creates the **Family Vault** folder and the **Family Index** Sheet.
3. Fill in the Members tab: name, WhatsApp number with country code, role, language.
4. Send "hi" to the test number from a family phone. You should get a welcome back
   within a few seconds.

## 6. Daily reminders

`POST /cron/reminders` sends `doc_reminder` to every member for each date whose reminder
is on (Status `confirmed` on the Dates tab) and whose "Remind days" match today. It needs the
header `X-Cron-Key` set to your admin connect key. The same call first removes extra copies
of papers that were filed twice.

On your laptop:

```sh
curl -X POST http://localhost:8080/cron/reminders -H "X-Cron-Key: $ADMIN_CONNECT_KEY"
# {"sent": 2, "copies_removed": 0, "papers_scanned": 0}
```

After the reminders, it also reads papers filed before the bot looked for expiry dates and
birthdays, for up to 90 seconds a run. To get through them at once, repeat this until
`left` is 0 (it sends no messages):

```sh
curl -X POST https://<url>/cron/scan -H "X-Cron-Key: $ADMIN_CONNECT_KEY"
# {"read": 14, "left": 9}
```

On Cloud Run, run it every morning at 9 AM India time:

```sh
gcloud scheduler jobs create http parent-helper-reminders --location asia-south1 \
  --schedule "0 9 * * *" --time-zone "Asia/Kolkata" \
  --uri "https://<url>/cron/reminders" --http-method POST \
  --headers "X-Cron-Key=<admin-connect-key>"
```
