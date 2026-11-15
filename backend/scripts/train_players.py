"""Convenience CLI to train the player-prop models.

Usage (from ``backend/``)::

    .\\.venv\\Scripts\\python.exe -m scripts.train_players

See ``data_pipeline/training/player_train.py`` for all options.
"""

from data_pipeline.training.player_train import main

if __name__ == "__main__":
    raise SystemExit(main())
