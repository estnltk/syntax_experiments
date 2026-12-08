import logging
from typing import List, Dict
#from .syntax_graph import SyntaxGraph
#from sqlalchemy import text
#from .models import Timex, Ner

# helpers
logger = logging.getLogger("ner_timex")

logging.basicConfig(
    format="%(asctime)s %(levelname)-8s %(message)s",
    level=logging.INFO,
    datefmt="%Y-%m-%d %H:%M:%S",
)



