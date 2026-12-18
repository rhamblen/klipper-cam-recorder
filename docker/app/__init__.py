"""klipper-cam-recorder: records a Klipper printer's camera for every print."""

# Single source of truth for the version. It titles the app and renders in the web page
# footer, so a deployed container can be identified at a glance. "-dev" = unreleased work
# on top of the last tag. tests/test_version.py keeps it in step with CHANGELOG.md.
__version__ = "0.1.0-dev"
