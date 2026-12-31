"""Constants for MySmartBlinds Local."""

DOMAIN = "mysmartblinds_local"
MANUFACTURER = "MySmartBlinds"
MODEL = "Tilt motor (first generation)"

# In the entry's data: every blind in the backup, with its key.
CONF_BLINDS = "blinds"
# In the entry's options.
CONF_ENABLED = "enabled"
CONF_POLL_MINUTES = "poll_minutes"
CONF_SETTINGS = "settings"

DEFAULT_POLL_MINUTES = 30
POLL_CHOICES = (0, 15, 30, 60)

# Settings of one blind, in percent of the tilt range.
OPEN_AT = "open_at"
CLOSE_AT = "close_at"
DEFAULT_OPEN_AT = 50
DEFAULT_CLOSE_AT = 100
