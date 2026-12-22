"""Import before NumPy: its matrix routines get one thread per process.

The matrices here are small (51 states), so more threads don't speed anything
up, and when several processes run at once they wait on each other instead: a
decomposition that takes 1 ms took 120. Which variable is obeyed depends on
the build: Fedora's NumPy goes through FlexiBLAS and OpenMP and only reads the
first, the wheels on PyPI read the second.
"""

import os

for name in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS"):
    os.environ.setdefault(name, "1")
