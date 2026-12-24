if __package__ == "tests":
    from src import client, collector, protocol

    import main
else:
    from .. import main
    from ..src import client, collector, protocol

__all__ = ["client", "collector", "main", "protocol"]
