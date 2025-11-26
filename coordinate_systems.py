# SPDX-FileCopyrightText: 2024 Blender Foundation
#
# SPDX-License-Identifier: GPL-2.0-or-later

"""
Coordinate System Conversion Module
Handles transformations between device IMU frame and Blender/OpenCV tracking frame
"""

import math
from typing import Tuple


# Coordinate system conventions:
# Device IMU: +X right, +Y up, +Z forward (device frame)
# Blender tracking: +X right, +Y up, -Z forward (camera looking down -Z)
# OpenCV convention: +X right, +Y down, +Z forward


def device_to_blender(x: float, y: float, z: float) -> Tuple[float, float, float]:
    """
    Convert from device IMU frame to Blender tracking frame
    
    Device: +X right, +Y up, +Z forward
    Blender: +X right, +Y up, -Z forward
    
    Args:
        x, y, z: Input vector in device frame
    
    Returns:
        (x, y, z) in Blender frame
    """
    # Flip Z axis
    return (x, y, -z)


def device_to_opencv(x: float, y: float, z: float) -> Tuple[float, float, float]:
    """
    Convert from device IMU frame to OpenCV frame
    
    Device: +X right, +Y up, +Z forward
    OpenCV: +X right, +Y down, +Z forward
    
    Args:
        x, y, z: Input vector in device frame
    
    Returns:
        (x, y, z) in OpenCV frame
    """
    # Flip Y axis
    return (x, -y, z)


def blender_to_opencv(x: float, y: float, z: float) -> Tuple[float, float, float]:
    """
    Convert from Blender frame to OpenCV frame
    
    Blender: +X right, +Y up, -Z forward
    OpenCV: +X right, +Y down, +Z forward
    
    Args:
        x, y, z: Input vector in Blender frame
    
    Returns:
        (x, y, z) in OpenCV frame
    """
    # Flip both Y and Z
    return (x, -y, -z)


def apply_coordinate_transform(
    vector: Tuple[float, float, float],
    transform_type: str = "device_to_blender"
) -> Tuple[float, float, float]:
    """
    Apply coordinate system transformation
    
    Args:
        vector: (x, y, z) tuple
        transform_type: One of:
            - "device_to_blender" (default)
            - "device_to_opencv"
            - "blender_to_opencv"
            - "none" (no transformation)
    
    Returns:
        Transformed (x, y, z) tuple
    """
    x, y, z = vector
    
    if transform_type == "device_to_blender":
        return device_to_blender(x, y, z)
    elif transform_type == "device_to_opencv":
        return device_to_opencv(x, y, z)
    elif transform_type == "blender_to_opencv":
        return blender_to_opencv(x, y, z)
    elif transform_type == "none":
        return (x, y, z)
    else:
        print(f"Warning: Unknown transform type '{transform_type}', using none")
        return (x, y, z)


def transform_imu_data(
    gyro: Tuple[float, float, float],
    accel: Tuple[float, float, float],
    mag: Tuple[float, float, float],
    transform_type: str = "device_to_blender"
) -> Tuple[Tuple[float, float, float], Tuple[float, float, float], Tuple[float, float, float]]:
    """
    Transform all IMU data vectors
    
    Args:
        gyro: Gyroscope data (x, y, z) in rad/s
        accel: Accelerometer data (x, y, z) in m/s²
        mag: Magnetometer data (x, y, z) in µT
        transform_type: Coordinate transform to apply
    
    Returns:
        (transformed_gyro, transformed_accel, transformed_mag)
    """
    gyro_t = apply_coordinate_transform(gyro, transform_type)
    accel_t = apply_coordinate_transform(accel, transform_type)
    mag_t = apply_coordinate_transform(mag, transform_type)
    
    return (gyro_t, accel_t, mag_t)

