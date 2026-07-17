import math


def compute_vol(radius: float, length: float) -> float:
    """_summary_

    Args:
        radius (float): mm
        length (float): mm

    Returns:
        float: ml
    """
    return math.pi * (radius**2) * length / 1000


if __name__ == "__main__":
    print(compute_vol(1.5, 230))
