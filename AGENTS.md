# OmaRoku local integration

The installed plugin at `~/.config/omarchy/plugins/io.github.labrat-0.omaroku` is a symlink to this repo. Changes hot-reload in the user's live shell; back up modified files and validate QML. Do not edit `/usr/share/omarchy`.

RAT-TUBE update actions are in `Panel.qml` and `bin/rattube.py`. The authoritative TV targets and installer are in `/home/labrat/rat-tube/tools/install_roku.py`; operating instructions are in `/home/labrat/rat-tube/docs/TV-UPDATES.md`. Keep the two TV update actions available and report the package and installed versions separately. Passwords must stay in a private terminal prompt.

Changes to casting, audio routing or the Miracast backend are outside the RAT-TUBE updater's scope. Preserve unrelated local edits there.
