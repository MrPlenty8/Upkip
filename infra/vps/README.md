# Order app on the VPS

Runs the customer portal and staff console beside Outreach, at https://orders.2-25-240-90.sslip.io. Outreach itself is not changed.

Install, as root on the VPS:

    git clone https://github.com/MrPlenty8/Upkip /opt/upkip && /opt/upkip/infra/vps/install

It prints the administrator's email and a new password once. Update later with:

    git -C /opt/upkip pull --ff-only && /opt/upkip/infra/vps/install

- It stops before changing anything if memory or disk is short, or if it cannot tell where Traefik keeps its addresses.
- Settings and generated secrets are in `/opt/upkip-orders/orders.env`. Run `install` again after changing them.
- **Customer emails are off** until `EMAIL_PROVIDER=smtp` and the mail account are filled in there. Portal notices still work, but password reset emails do not. SMS, WhatsApp and payments have no live provider yet.
- Backups run every night and before each update, encrypted, in `/opt/upkip-orders/backups` for 30 days. Copy them **and** `/opt/upkip-orders/backup.key` off the server: one is useless without the other.
- Restore: `/opt/upkip/infra/vps/restore /opt/upkip-orders/backups/<time> --yes`. This replaces all current data.
- Website enquiries do not arrive here yet.
- The app's database user also owns the audit log table, so the separate database user advised in the runbook is still to do.
