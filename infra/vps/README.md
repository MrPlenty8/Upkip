# Order app on the VPS

Runs the customer portal and staff console beside Outreach, at https://orders.2-25-240-90.sslip.io. Outreach itself is not changed.

Install, as root on the VPS:

    git clone https://github.com/MrPlenty8/Upkip /opt/upkip && /opt/upkip/infra/vps/install

It prints the administrator's email and a new password once. Update later with:

    git -C /opt/upkip pull --ff-only && /opt/upkip/infra/vps/install

- It stops before changing anything if memory or disk is short, or if it cannot tell where Traefik keeps its addresses.
- Settings and generated secrets are in `/opt/upkip-orders/orders.env`. Run `install` again after changing them.
- **Customer messages start as "manual":** the app writes each email or WhatsApp message, and a person sends it under Support, Ready messages. Nothing is sent by itself until you choose `EMAIL_PROVIDER=smtp` or `WHATSAPP_PROVIDER=cloud`. Password reset emails need `smtp`. SMS and payments have no live provider yet.
- Backups run every night and before each update, encrypted, in `/opt/upkip-orders/backups` for 30 days. Copy them **and** `/opt/upkip-orders/backup.key` off the server: one is useless without the other.
- Restore: `/opt/upkip/infra/vps/restore /opt/upkip-orders/backups/<time> --yes`. This replaces all current data.
- **First sign-in:** fill in Admin, Company details. Until the bank details are there, invoices wait for you instead of going out.
- The app's database user also owns the audit log table, so the separate database user advised in the runbook is still to do.

## Website enquiries

`install` copies the key that Outreach and the website already share. If it says enquiries are not connected, create the Upkip key in Outreach under Connections and run it again. Run it again after changing that key too.

Then, in `.env` on the website's own server, change one line and keep the secret as it is:

    outreach.endpoint = https://orders.2-25-240-90.sslip.io/intake/requests

Each enquiry becomes a request here, and a copy still goes to Outreach.

## WhatsApp without tapping send

1. In Meta's developer site, create a business app with WhatsApp and add your number.
2. Create a message template named `upkip_update`, category Utility, language English, with this body:

       Hello {{1}}, here is an update from Upkip: {{2}} Reply STOP to stop WhatsApp updates.

3. In `/opt/upkip-orders/orders.env`, set `WHATSAPP_PHONE_ID`, `WHATSAPP_TOKEN` (a permanent system user token) and `WHATSAPP_APP_SECRET`, change `WHATSAPP_PROVIDER` to `cloud`, and run `install`.
4. At Meta, set the webhook to `https://orders.2-25-240-90.sslip.io/api/webhooks/whatsapp` with the `WHATSAPP_VERIFY_TOKEN` from that file, and subscribe to `messages`.

This connection is tested against a stand-in for Meta, not yet against Meta itself. Send one message to your own phone first.
