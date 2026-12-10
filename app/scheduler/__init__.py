"""The scheduling algorithm.

Pure: it takes plain data and returns plain data, and never touches the database. So the
exact solver and the greedy share one input, and the tests need no
database. `app/services/planning/scheduling.py` builds the input from the database and saves the
result.
"""
