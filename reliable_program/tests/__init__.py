if __package__ == "tests":
    import main
else:
    from .. import main

__all__ = ["main"]
