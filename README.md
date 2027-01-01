# DailyWord

A Django application for learning new words with AI-generated definitions and images.

## Features

- **Dictionaries**: Organize words into themed collections
- **Words**: Store vocabulary with definitions, examples, pronunciation, and images
- **Daily Word API**: Get a different word each day for any dictionary
- **Admin Interface**: Full Django admin for managing all content

## Setup

### Install Dependencies

Using `uv`:

```bash
uv sync
```

### Database Setup

Run migrations:

```bash
uv run django-admin migrate
```

Create a superuser for admin access:

```bash
uv run django-admin createsuperuser
```

## Running the Development Server

```bash
uv run django-admin runserver
```

The server will be available at `http://127.0.0.1:8000/`

Admin interface: `http://127.0.0.1:8000/admin/`

## Management Commands

### Create a Dictionary

```bash
uv run django-admin create_dictionary "English Vocabulary" \
  --prompt="intermediate English vocabulary words about cooking and food" \
  --slug=english-vocabulary
```

Options:

- `--prompt`: Prompt used for AI word generation (required)
- `--slug`: Custom URL-friendly slug (auto-generated if not provided)

### Generate Words with AI

Generate vocabulary words for a dictionary using AI:

```bash
uv run django-admin generate_words english-vocabulary --count=20
```

Options:

- `--count`: Number of words to generate (default: 10)
- `--dry-run`: Preview words without saving

## Running Tests

Run all tests with coverage:

```bash
uv run pytest --cov
```

## Code Quality Tools

```bash
prek run -va
```

## Deployment

Use the provided `Dockerfile` to build and deploy the application.

Set the environment variables as in `.env.example`.

Exposed port: `8000`.

### Home Assistant app

You can deploy this as Home Assistant app as well. It's very much a work-in-progress as everything else.
To do so, go to the app store, open the repositories dialog and add `https://github.com/serl/DailyWord`. You should then see "Daily Word" among the available apps.

Currently, it'll just run the Django server on your Home Assistant device, on port 32459.

Since I don't understand yet if/how to run commands on the container deployed with this strategy, in order to fill users/dictionaries/words, you can run the app locally, then export the data using this command:

```bash
uv run django-admin dumpdata --indent 2 --exclude auth.permission --exclude contenttypes --exclude sessions --output dailyword.json
```

Then, upload this file to your Home Assistant device in `/share`. The container will pick it up and load the data at startup. **Delete the file** after that to avoid loading it again on next startups.

#### Releasing a new version

[release-please](https://github.com/googleapis/release-please) keeps a release PR open with the next version and its changelog, which Home Assistant shows when offering the update.

Home Assistant can offer the new version as soon as the PR is merged, but installing it fails until the images are published, which takes a few minutes.

This image is specific to Home Assistant: use the `Dockerfile` for any other deployment.

Images are signed with [Cosign](https://docs.sigstore.dev/cosign/). To verify that one was built by this repository:

```bash
cosign verify ghcr.io/serl/dailyword-hass:<version> \
  --certificate-oidc-issuer https://token.actions.githubusercontent.com \
  --certificate-identity https://github.com/serl/DailyWord/.github/workflows/publish.yml@refs/heads/main
```

#### Testing local changes

Clone this repository in the `/addons` directory of your Home Assistant device and remove the `image` line from `config.yaml`, so that the app is built from source instead of being pulled. After refreshing the app store, you should see "Daily Word" as a local app.

### Using in ESPHome

To display the Daily Word using ESPHome, here's the relevant snippet:

```yaml
wifi:
  # your network's configuration
  on_connect:
    then: # refresh when the device connects, including after a reboot
      - component.update: image_cmp

binary_sensor:
  - platform: gpio
    pin: ...
    on_press:
      then: # refresh the image from a physical button
        - component.update: image_cmp

button:
  - id: refresh_button
    platform: template
    name: "Refresh"
    icon: mdi:refresh
    on_press:
      then: # refresh the image from Home Assistant
        - component.update: image_cmp

time:
  - platform: homeassistant
    on_time:
      - seconds: 0
        minutes: 0
        hours: 5
        then: # refresh every morning at 5
          - component.update: image_cmp

http_request:

image:
  - id: image_cmp
    platform: online_image
    url: http://homeassistant.local:32459/english-vocabulary/960x540/
    format: PNG
    type: grayscale
    on_download_finished:
      then:
        - component.update: display_cmp

display:
  - id: display_cmp
    update_interval: never
    # your component's configuration
    lambda: |-
      it.image(0, 0, id(image_cmp));
```
