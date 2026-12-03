# Setup

Steps that need your own accounts. Start part 1 today: Meta's reviews are the slowest
part of the whole plan.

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
gcloud projects create parent-helper-alpha
gcloud config set project parent-helper-alpha
gcloud services enable run.googleapis.com cloudbuild.googleapis.com \
  artifactregistry.googleapis.com secretmanager.googleapis.com \
  drive.googleapis.com sheets.googleapis.com
```

1. OAuth consent screen: **External**, publishing status **Testing**, add your Google
   account as a test user, and add only the scope `.../auth/drive.file`.
2. Credentials > Create OAuth client ID > **Web application**. Add the redirect URI
   `https://<your Cloud Run URL>/oauth/callback` after the first deploy.

## 3. Secrets

```sh
for s in whatsapp-verify-token whatsapp-app-secret whatsapp-access-token \
         google-client-secret admin-connect-key; do
  gcloud secrets create "$s" --replication-policy=automatic
done
printf '%s' 'the-value' | gcloud secrets versions add whatsapp-app-secret --data-file=-
# ...repeat for each secret. Pick random strings for the verify token and admin key.

gcloud secrets create family-vault-state --replication-policy=automatic
```

Give the Cloud Run service account access (the default compute account unless you
made your own):

```sh
SA="$(gcloud projects describe parent-helper-alpha --format='value(projectNumber)')-compute@developer.gserviceaccount.com"
gcloud projects add-iam-policy-binding parent-helper-alpha \
  --member="serviceAccount:$SA" --role=roles/secretmanager.secretAccessor
gcloud secrets add-iam-policy-binding family-vault-state \
  --member="serviceAccount:$SA" --role=roles/secretmanager.secretVersionAdder
```

## 4. Deploy

`--no-cpu-throttling` matters: the app answers Meta first and finishes the work
afterwards, which needs the CPU to stay on after the response.

```sh
gcloud run deploy parent-helper --source . --region asia-south1 \
  --allow-unauthenticated --no-cpu-throttling --min-instances 0 --max-instances 2 \
  --set-env-vars "WHATSAPP_PHONE_NUMBER_ID=...,GOOGLE_CLIENT_ID=...,PUBLIC_BASE_URL=https://...,GCP_PROJECT=parent-helper-alpha" \
  --set-secrets "WHATSAPP_VERIFY_TOKEN=whatsapp-verify-token:latest,WHATSAPP_APP_SECRET=whatsapp-app-secret:latest,WHATSAPP_ACCESS_TOKEN=whatsapp-access-token:latest,GOOGLE_CLIENT_SECRET=google-client-secret:latest,ADMIN_CONNECT_KEY=admin-connect-key:latest"
```

`PUBLIC_BASE_URL` is the service URL that the first deploy prints; redeploy once with it set.

## 5. Connect everything

1. In the Meta app, WhatsApp > Configuration: callback URL `https://<url>/webhook`,
   verify token = your `whatsapp-verify-token`, subscribe to the **messages** field.
2. Open `https://<url>/connect?key=<admin-connect-key>` and sign in with Google.
   This creates the **Family Vault** folder and the **Family Index** Sheet.
3. Fill in the Members tab: name, WhatsApp number with country code, role, language.
4. Send "hi" to the test number from a family phone. You should get a welcome back
   within a few seconds.
