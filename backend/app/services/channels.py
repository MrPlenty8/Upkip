from dataclasses import dataclass


@dataclass(frozen=True)
class ChannelConsent:
    whatsapp: bool = False
    sms: bool = False
    email: bool = False


def select_channels(consent: ChannelConsent, preferred: str = "email") -> list[str]:
    available = {
        "whatsapp": consent.whatsapp,
        "sms": consent.sms,
        "email": consent.email,
    }
    order = [preferred] + [channel for channel in available if channel != preferred]
    return [channel for channel in order if available.get(channel, False)]
