# Wheels fetched ahead of the image build

`./run.sh` (and `make wheels`) fills this folder with the largest Python
packages named in `uv.lock`, using `scripts/fetch_wheels.py`. The image build
installs them from here instead of downloading them itself.

Why: the hospital's link limits every connection to a few kilobytes a second.
The build downloads each package over a single connection, so a 40 MB package
takes over an hour; the script fetches the same file in many small pieces at
once, in minutes, can be interrupted and resumed, and checks the result
against the checksum in `uv.lock`.

The `.whl` files are not committed. An empty folder is fine: the build then
downloads everything itself, as before.
