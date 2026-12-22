#!/usr/bin/env python
# coding: utf-8

#!pip install SQLAlchemy

# ## Collecting verb transactions NER and TIMEX data
# 
# As a result of running the script, a database file `v40_timex_ner<datetime>.db`, is generated.
# 
# Input:
# 
# - Ner and Timex layers in database
# 
# Output:
# 
# - Verb transactions Timex and NER database: `v40_timex_ner<datetime>.db`.
# 
# 
# For both NER and TIMEX, if the phrase contained multiple words separated by spaces then each word will have its own row in the table. For example if NER was "Mari Murakas" - PER, then the phrase had a list of words ["Mari", "Murakas"] and each word in the list creates a row in the table with ner_tag = PER.  
# Timex phrases were not a list and might not fully overlap with words. So the words that were part of or overlapped with the phrase were included as part of the phrase. Then again, each word has a row in the final table with the same timex tag.
# 
# This is done so that when transactions table has only one of the words from a ner/timex phrase then it will still get a tag.
# 
# ### Table 1
# 
# **timex**
# 
# | Väli             | Tüüp | Kirjeldus                 | Näide | Märkus |
# | ---------------- | ---- | ------------------------- | ----- | ------ |
# | id               | int  | rea unikaalne ID          |       |        |
# | text_id               | int  | teksti ID korpuses       |       |        |
# | sent_idx               | int  | lause indeks tekstis (alates 0-st)          |       |        |
# | loc              | int  | sõna positsioon lauses    |       |        |
# | timex_text       | str  | TIMEX fraasi sõna                |       |        |
# | timex_id         | int  | TIMEX fraasi id lauses    |       |        |
# | timex_type       | str  | TIMEX tüüp                |       |        |
# | members    | int  | TIMEX fraasi liikmete arv |       |        |
# | timex_start    | int  | TIMEX fraasi alguse indeks |       |        |
# | timex_end    | int  | TIMEX fraasi lõpu indeks |       |        |
# 
# ### Table 2
# 
# **ner**
# 
# | Väli        | Tüüp | Kirjeldus               | Näide | Märkus |
# | ----------- | ---- | ----------------------- | ----- | ------ |
# | id          | int  | rea unikaalne ID        |       |        |
# | text_id               | int  | teksti ID korpuses       |       |        |
# | sent_idx               | int  | lause indeks tekstis (alates 0-st)          |       |        |
# | loc         | int  | sõna positsioon lauses  |       |        |
# | ner_text       | str  | NER fraasi sõna                |       |        |
# | ner_id      | int  | NER fraasi id lauses    |       |        |
# | ner_tag     | int  | NER taglauses           |       |        |
# | members | int  | NER fraasi liikmete arv |       |        |
#  

import os
import sys
import pandas as pd
import math
import helpers.collect as collect

from sqlalchemy import create_engine, text
from sqlalchemy.orm import  Session
from estnltk.storage.postgres import PostgresStorage, IndexQuery
from read_config import read_config
#from helpers.syntax_graph import SyntaxGraph
#from helpers.models import Base, Ner, Timex
from datetime import datetime
from pathlib import Path

import sqlite3

#ROOT = Path(os.getcwd()).parent.parent.parent
#sys.path.append(ROOT / "common_code")


# result database with ner and timex data
date_time = datetime.now().strftime("%Y%m%d-%H%M%S")
RESULT_DB = f"v40_ner_timex_{date_time}.db"

# layers used for data extracted
mylayer = "morphosyntax_v2026_12_07"
LAYERS = ["estbert_ner_v2025_12", mylayer,  "timexes_v2025_12", "sentences", "words"]

# collection of koondkorpus sentences
COLLECTION_NAME = 'balanced_and_reference_corpus'
conf_file = "database_conf.ini"

# batch size to write in local db-file
BATCH_SIZE = 5000


# ## Connect to db
# read configuration
root = os.getcwd()
file_name = conf_file
if os.path.isfile(file_name):
    fname = os.path.basename(file_name).split('/')[-1]
    config = read_config(fname, file_name)
else:
    print("Could not find the specified configuration file.")
    raise SystemExit

print("sslmode:", config["target_database"]["sslmode"])
storage = PostgresStorage(host=config["target_database"]["host"],
                          port=config["target_database"]["port"],
                          dbname=config["target_database"]["database_name"],
                          user=config["target_database"]["username"],
                          password=config["target_database"]["password"],
                          schema=config["target_database"]["work_schema"], 
                          role= config["target_database"]["role"], 
                          sslmode=config["target_database"]["sslmode"], 
                          temporary=False)


# ## Creating tables

conn = sqlite3.connect(RESULT_DB)
cur = conn.cursor()

cur.execute(f"DROP TABLE if exists ner")
cur.execute(f"DROP TABLE if exists timex")

cur.execute("""
    CREATE TABLE IF NOT EXISTS ner (
        id INTEGER, 
        text_id INTEGER, 
        sent_idx INTEGER, 
        loc INTEGER, 
        members INTEGER, 
        ner_text TEXT, 
        ner_tag TEXT, 
        ner_id INTEGER
    )
""")

conn.commit()

cur.execute("""
    CREATE TABLE IF NOT EXISTS timex (
        id INTEGER, 
        text_id INTEGER, 
        sent_idx INTEGER, 
        loc INTEGER, 
        members INTEGER, 
        timex_text TEXT, 
        timex_type TEXT, 
        timex_id INTEGER,
        timex_start INTEGER,
        timex_end INTEGER
    )
""")

conn.commit()



# ## Workflow

INSERT_SQL_NER = """
INSERT INTO 
ner(id, text_id, sent_idx, loc, members, ner_text, ner_tag, ner_id) 
VALUES (:id, :text_id, :sent_idx, :loc, :members, :ner_text, :ner_tag, :ner_id)
"""
# VALUES(?,?,?,?,?,?,?,?)

INSERT_SQL_TIMEX = """
INSERT INTO 
timex(id, text_id, sent_idx, loc, members, timex_text, timex_type, timex_id, timex_start, timex_end) 
VALUES (:id, :text_id, :sent_idx, :loc, :members, :timex_text, :timex_type, :timex_id, :timex_start, :timex_end)
"""
# VALUES(?,?,?,?,?,?,?,?,?,?)


def save_ner_batch(conn, data):
    conn.executemany(INSERT_SQL_NER, data)
    conn.commit()

def save_timex_batch(conn, data):
    conn.executemany(INSERT_SQL_TIMEX, data)
    conn.commit()

def overlaps(span1_start, span1_end, span2_start, span2_end):
    return span1_start < span2_end and span1_end > span2_start


collection = storage[COLLECTION_NAME]
collection.selected_layers = LAYERS
logger = collect.logger


ner_rows = []
ner_uid = 0

timex_rows = []
timex_uid = 0

len_collection = len(collection)
for text_id in range(len_collection):
    text = collection[text_id]

    #print(text_id, text, "\n\n")

    sentences = text['sentences']
    words = text['words']
    ners = text['estbert_ner_v2025_12']
    timexes = text['timexes_v2025_12']

    for sentence_id, sentence in enumerate(sentences):

        # words belonging to this sentence
        sent_words = [w for w in words if w.start >= sentence.start and w.end <= sentence.end]

        for ner_id, ner in enumerate(ners):

            # skip entities not fully inside current sentence
            if ner.start < sentence.start or ner.end > sentence.end:
                continue

            # all words covered by this entity
            entity_words = [
                (pos, word)
                for pos, word in enumerate(sent_words)
                if word.start >= ner.start and word.end <= ner.end
            ]

            for pos, word in entity_words:
                ner_rows.append({
                    'id': ner_uid,
                    'text_id': text_id,
                    'sent_idx': sentence_id,
                    'loc': pos+1,          # 1-based indexing like transaction_row loc
                    'members': len(ner),
                    'ner_text': word.text,
                    "ner_tag": ner.nertag,
                    "ner_id": ner_id
                })
                ner_uid += 1


        for timex_id, timex in enumerate(timexes):

            # skip entities not fully inside current sentence
            if timex.start < sentence.start or timex.end > sentence.end:
                continue

            # all words covered by this entity
            entity_words = [
                (pos, word)
                for pos, word in enumerate(sent_words)
                if overlaps(word.start, word.end, timex.start, timex.end)
            ]

            for pos, word in entity_words:
                timex_rows.append({
                    'id': timex_uid,
                    'text_id': text_id,
                    'sent_idx': sentence_id,
                    'loc': pos+1,          # 1-based indexing like transaction_row loc
                    'members': len(entity_words),
                    'timex_text': word.text,
                    "timex_type": timex.type,
                    "timex_id": timex_id,
                    "timex_start": timex.start,
                    "timex_end": timex.end,
                })
                timex_uid += 1



    if len(ner_rows) > BATCH_SIZE:
        save_ner_batch(conn, ner_rows)
        logger.info("write ner to db")
        ner_rows = []

    if len(timex_rows) > BATCH_SIZE:
        save_timex_batch(conn, timex_rows)
        logger.info("write timex to db")
        timex_rows = []

    #break 

#df_ner = pd.DataFrame(ner_rows)
#df_timex = pd.DataFrame(timex_rows)

if len(ner_rows):
    save_ner_batch(conn, ner_rows)

if len(timex_rows):
    save_timex_batch(conn, timex_rows)


logger.info(f"Texts checked: {text_id}")
logger.info("Done.")

conn.close()

storage.close()




