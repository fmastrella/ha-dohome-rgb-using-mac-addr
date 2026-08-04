"""Constants for DoHome RGB Using MAC Address."""

from homeassistant.const import CONF_HOST as HA_CONF_HOST

DOMAIN = "dohome_rgb_mac"
NAME = "DoHome RGB Using MAC Address"
CONF_HOST = HA_CONF_HOST
CONF_MAC = "mac_address"
CONF_SUBNET = "subnet"
CONF_INFO = "info"
DEFAULT_SCAN_INTERVAL = 10
CONF_CONNECTION_STATE = "connection_state"
INTEGRATION_VERSION = "0.2.1"
DOHOME_TCP_PORT = 5555
