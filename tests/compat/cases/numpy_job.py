"""A numpy job: scale the columns of a matrix. One column has no spread."""

import numpy as np


def normalize(matrix):
    spread = matrix.std(axis=0)
    with np.errstate(invalid="ignore", divide="ignore"):
        return (matrix - matrix.mean(axis=0)) / spread  # 0 / 0 in one column


def main():
    matrix = np.array([[1.0, 5.0], [2.0, 5.0], [3.0, 5.0]])
    scaled = normalize(matrix)
    print(scaled.shape, int(np.isnan(scaled).sum()))


if __name__ == "__main__":
    main()
