"""The scheduling algorithm.

Pure: it takes plain data and returns plain data, and never touches the database. So the
greedy solver and the CP-SAT solver (step 10) can share one input, and the tests need no
database. `app/services/scheduling.py` builds the input from the database and saves the
result.
"""
