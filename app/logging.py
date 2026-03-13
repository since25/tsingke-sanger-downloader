from loguru import logger


def configure_logging() -> None:
    logger.remove()
    logger.add(
        sink=lambda message: print(message, end=""),
        level="INFO",
        format="<green>{time:YYYY-MM-DD HH:mm:ss}</green> | <level>{level}</level> | {message}",
    )
