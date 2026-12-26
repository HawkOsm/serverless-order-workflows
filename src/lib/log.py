"""One logger for all Lambdas.

With the JSON log format (template.yaml), Lambda writes each log call as one JSON line. Fields
given in `extra` become fields of that line. Give both IDs in every line you add, so that one
search finds everything about an order (README section 7):

    logger.info("stock taken", extra={"orderId": order_id, "executionId": execution_id})
"""
import logging

logger = logging.getLogger()
logger.setLevel(logging.INFO)
logging.getLogger("botocore").setLevel(logging.WARNING)  # it logs a line at every cold start
