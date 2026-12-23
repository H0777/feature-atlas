# Feature Atlas 0.10.0 and existing maps

Feature Atlas now handles the in-task workflow previously provided by `living-feature-map`. Projects that explicitly requested those updates keep that behavior. Other projects default to manual updates. See [the workflow](../skills/feature-atlas/SKILL.md#maintain-a-feature-map-in-the-same-task) for writer roles and recovery.

Register only [Feature Atlas](../skills/feature-atlas/SKILL.md). Keep the approved project ID, writer, map path and update policy in the project guide. Leave v1 Markdown, including both markers and the history, untouched. Back up old instructions and scripts outside the skill search paths.

The [redirect](living-feature-map/living-feature-map.md) is for existing links or explicit legacy lookups. A host that discovers every SKILL.md should only have the canonical entry. Prefer linking instructions directly to Feature Atlas. Verify discovery from the project root as well as from an empty folder.

For existing standalone callers, place the [forwarder](living-feature-map/scripts/map.py) at the former script path. Set `FEATURE_ATLAS_MAP_CLI` in the trusted calling environment to the absolute path of the verified release's `scripts/map.py` outside the project. The default is the local Hermes release path under the user's home. Never point it at the Atlas launcher or a second forwarder. Re-read before writing with a different client. Both clients share one map and lock.
