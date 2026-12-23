# Documentation

## App Setup

- Install this app to Home Assistant using the method referenced in the repository
  [README](https://github.com/tlskinneriv/hassio-addons/blob/master/README.md)
- Navigate to this app's Info tab in Home Assistant, configure it to start on boot, then start the app

NOTE: If the accompanying custom integration, [Ambient Weather Local](https://github.com/tlskinneriv/awnet_local), is
not configured before starting this app, errors will be reported in the app logs since it cannot contact the
service for updates. See the [Configuration](https://github.com/tlskinneriv/awnet_local#configuration) section for the
custom integration for setup instructions. Once the custom integration is loaded, the app can be restarted for
service calls to work properly.

### Discovery

This app supports discovery via HA Supervisor when installed with v1.4.0 or later of the [Ambient Weather
Local](https://github.com/tlskinneriv/awnet_local) integration. Install the integration, then install this app, then
configure your weather station to point at the app, and it should show discovery entries on the integrations page in HA.

### App Options

| Name                       | Default | Description                                                                                  |
| -------------------------- | ------- | -------------------------------------------------------------------------------------------- |
| Log Level                  | WARNING | Logging level for outputting messages to the app logs.                                       |
| MAC Address Override       | n/a     | Override the MAC address/PASSKEY of the messages sent by the device.                         |
| Home Assistant API Timeout | 10s     | Timeout for requests when the app is sending data to the Home Assistant API                  |
| HTTP Request Timeout       | 30s     | Timeout for HTTP requests from the weather station to the app when the app is receiving data |
| Maximum Threads            | 8       | Maximum number of threads for concurrent requests                                            |

#### Log Level Options

- **INFO** will show the raw data being sent to the service
- **DEBUG** will show all available log entries

## Ambient Weather Configuration

_These instructions are adapted from the Android app, but should be similar on other platforms_

- Navigate to your device in the awnet app
- Use the "Next" button in the upper right to navigate to the "Customized" page
- Configure the customized data upload with the following:
  - Protocol Type Same As: Ambient Weather
  - Server IP / Hostname: (your Home Assistant IP/hostname)
  - Path: ? (Literally the '?' character to send the data as a query string to the web server)
  - Port: (Port the app is listening on, default 7080)
  - Upload Interval: (user determined, how often to send data to Home Assistant)
- Click "Save" at the bottom of the form
- Use the "Finish" button in the upper right to complete configuration

## Non-HA OS Options

The following options have been minimally tested, but should work properly. By default, the container/script
will listen on all IP addresses on port 7080.

### Container Setup without HA OS (e.g. HA Docker)

Obtain the container from the GitHub registry for your platform:

- aarch64: ghcr.io/tlskinneriv/aarch64-app-awnet_to_hass
- amd64: ghcr.io/tlskinneriv/amd64-app-awnet_to_hass

Run the container with at least the following environment variables set:

- HA_API_BASE_URL: The base URL to your HA instance's API; e.g. http://homeassistant.local:8123/api/
- HA_API_AUTH_TOKEN: A long-lived access token for HA. Create one under user profile -> security.

See the header comments in the [awnet.py][awnet.py] script for additional details and settings.

### Script Setup for use with HA Core

Obtain the [awnet.py][awnet.py] script.

Run the script with at least the following environment variables set:

- HA_API_BASE_URL: The base URL to your HA instance's API; e.g. http://homeassistant.local:8123/api/
- HA_API_AUTH_TOKEN: A long-lived access token for HA. Create one under user profile -> security.

See the header comments in the [awnet.py][awnet.py] script for additional details and settings.

[awnet.py]: https://github.com/tlskinneriv/hassio-addons/blob/master/awnet/rootfs/awnet.py
