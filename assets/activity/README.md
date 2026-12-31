# Daily profile rotation and contribution artwork

The profile cycles through Classic (blue and gold), Mountain Lookout, Mixtape and Koi, one theme per day. The cycle starts with Classic on December 29, 2026. The date selects the theme, so retries on the same day keep the design and missed runs need no recovery.

The workflow is scheduled for 5:23 a.m. in America/Chicago. It requests the public GitHub contribution calendar through the preceding calendar date in Chicago. Calendar cells use UTC. The source range, retrieval time, source URLs and all 168 counts are preserved in calendar.json. Each building represents an active day and its height is proportional to the contribution count.

Edit the bio, projects and links once in the root README. The script changes only the artwork paths and snapshot caption. Mountain Lookout uses the base assets. The other editions use assets/themes, with Classic sharing the base stack. Mixtape and Koi include matching stack badges and separate mobile and desktop skyline backgrounds. Their badge icons use the same [sources and licenses](../stack/SOURCES.md). When adding a badge, include its Mixtape and Koi versions and update the stack count tests.

The [refresh workflow](https://github.com/pokharelsandeep333-commits/pokharelsandeep333-commits/actions/workflows/refresh-activity.yml) also supports **Run workflow** on main. It validates the generator before fetching the public calendar and commits only README.md, calendar.json, and the four skyline images when those files change. Identical data preserves its original retrieval timestamp, so repeated runs do not create empty update commits.

From the repository root, refresh to an explicit calendar date. The theme is selected for the following day.

    python "scripts/update-activity-art.py" --through "2026-10-25"

Rebuild the existing snapshot without a network request:

    python "scripts/update-activity-art.py" --through "2026-10-25" --from-cache

The generator uses only Python's standard library and anonymous public HTTPS requests. No personal access token or custom secret is needed. The publishing job uses GitHub's built-in token with contents write permission; pull-request validation has read-only permissions and no persisted checkout credentials. Official Actions are pinned to full commit SHAs, and generated updates never force-push.

Missing calendar days, invalid cached records, or changed tooltip formats stop generation rather than inventing data. The README caption and all artwork are validated before files are replaced. GitHub may delay scheduled runs; its normal inactivity rules for public repository schedules also apply.

Run the regression suite from the repository root:

    python -m unittest discover -s "scripts/tests" -p "test_*.py" -v

The layout takes inspiration from contribution-based profile artwork such as [Platane's README](https://github.com/Platane/Platane). The skyline renderer and visual design are original.
