from app.services.channels import ChannelConsent, select_channels


def test_select_channels_prefers_whatsapp_then_sms_then_email_for_consented_customer() -> None:
    consent = ChannelConsent(whatsapp=True, sms=True, email=True)

    assert select_channels(consent, preferred="whatsapp") == ["whatsapp", "sms", "email"]


def test_select_channels_skips_opted_out_channels() -> None:
    consent = ChannelConsent(whatsapp=False, sms=True, email=True)

    assert select_channels(consent, preferred="whatsapp") == ["sms", "email"]
