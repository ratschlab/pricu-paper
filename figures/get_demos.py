"""Download and import the open demo datasets with pricu (no account needed).

The demos are the sources of the ``demo`` set in config/distributions.json. Each goes
to the source's data directory (config/paths.local.json, else pricu's default).
Raw files already present and tables already imported are skipped, so a second run
does nothing. Prints only the source names and directories.

    python -m figures.get_demos
"""

from __future__ import annotations

import argparse

import pricu

from figures import settings


def main() -> None:
    cfg = settings.load()
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--sources", nargs="+", default=cfg["sets"]["demo"])
    args = parser.parse_args()
    for source in args.sources:
        if settings.source_set(cfg, source) != "demo":
            raise SystemExit(f"{source} is not an open demo; credentialed data is never downloaded here")
        data_dir = settings.data_dir(source)
        pricu.download_src(source, data_dir, verbose=False)
        pricu.import_src(source, data_dir, verbose=False)
        print(f"{source}: ready in {data_dir or 'the pricu default data directory'}")


if __name__ == "__main__":
    main()
