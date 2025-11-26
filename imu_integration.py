# SPDX-FileCopyrightText: 2024 Blender Foundation
#
# SPDX-License-Identifier: GPL-2.0-or-later

"""
IMU Integration Module
Core algorithms for using IMU data to improve motion tracking
"""

import math
from typing import Tuple, List, Optional, Any

try:
    from .imu_parser import IMUData
except ImportError:
    # Fallback for direct execution
    from imu_parser import IMUData


def calculate_motion_magnitude(
    gyro_data: Tuple[float, float, float],
    accel_data: Tuple[float, float, float]
) -> float:
    """
    Compute total camera motion magnitude from gyro angular velocity
    
    Args:
        gyro_data: (x, y, z) angular velocity in rad/s
        accel_data: (x, y, z) acceleration in m/s² (optional, for future use)
    
    Returns:
        Motion magnitude (scalar value for adjusting tracking parameters)
    """
    gx, gy, gz = gyro_data
    
    # Calculate angular velocity magnitude
    gyro_magnitude = math.sqrt(gx * gx + gy * gy + gz * gz)
    
    # Convert to degrees per second for easier interpretation
    angular_velocity_deg = gyro_magnitude * 180.0 / math.pi
    
    return angular_velocity_deg


def predict_feature_displacement(
    gyro: Tuple[float, float, float],
    time_delta: float,
    focal_length: float,
    image_size: Tuple[int, int],
    distance: Optional[float] = None
) -> Tuple[float, float]:
    """
    Use gyroscope data to predict pixel displacement of features
    
    Args:
        gyro: (x, y, z) angular velocity in rad/s
        time_delta: Time between frames in seconds
        focal_length: Camera focal length in pixels
        image_size: (width, height) of image in pixels
        distance: Distance to object in meters (None = infinity, no parallax)
    
    Returns:
        (dx, dy) expected feature movement in pixels
    """
    gx, gy, gz = gyro
    
    # Angular displacement in radians
    angular_displacement_x = gx * time_delta  # Rotation around X axis (pitch)
    angular_displacement_y = gy * time_delta  # Rotation around Y axis (yaw)
    angular_displacement_z = gz * time_delta  # Rotation around Z axis (roll)
    
    # For small angles, pixel displacement can be approximated
    # For rotation around Y (yaw): horizontal displacement
    # For rotation around X (pitch): vertical displacement
    # For rotation around Z (roll): rotation (affects both, but typically smaller)
    
    # Approximate pixel displacement
    # Assuming camera is looking at center of image
    center_x = image_size[0] / 2.0
    center_y = image_size[1] / 2.0
    
    # Base displacement (for objects at infinity)
    dx_yaw_base = angular_displacement_y * focal_length
    dy_pitch_base = angular_displacement_x * focal_length
    
    # Apply parallax correction if distance is provided
    if distance is not None and distance > 0:
        # Parallax factor: closer objects move more in image space for the same camera rotation
        # 
        # For a camera rotation, a point at distance d from camera:
        # - Base displacement (infinity): angle × focal_length
        # - Parallax correction: the closer the object, the more it appears to move
        #
        # Simplified parallax model:
        # parallax_factor ≈ 1 + (sensor_width / distance)
        # where sensor_width and distance need to be in same units
        
        # Approximate sensor width (assuming full-frame 36mm sensor)
        # This is a reasonable default for most cameras
        sensor_width_mm = 36.0  # Full frame sensor width in mm
        sensor_width_m = sensor_width_mm / 1000.0  # Convert to meters
        
        # Estimate focal length in mm from pixels
        # focal_length_pixels / image_width_pixels ≈ focal_length_mm / sensor_width_mm
        focal_length_mm = (focal_length / image_size[0]) * sensor_width_mm
        
        # Parallax correction factor
        # For close objects (small distance), parallax is significant
        # For far objects (large distance), parallax approaches zero
        # Simple model: parallax_factor = 1 + (sensor_width / distance)
        # This means objects at distance = sensor_width will move 2x more than at infinity
        parallax_factor = 1.0 + (sensor_width_m / distance)
        
        # Apply parallax correction
        dx_yaw = dx_yaw_base * parallax_factor
        dy_pitch = dy_pitch_base * parallax_factor
    else:
        # No distance info - assume infinity (no parallax)
        dx_yaw = dx_yaw_base
        dy_pitch = dy_pitch_base
    
    # Roll contributes to both axes (simplified, less affected by distance)
    dx_roll = angular_displacement_z * center_y * 0.5  # Simplified
    dy_roll = angular_displacement_z * center_x * 0.5  # Simplified
    
    dx = dx_yaw + dx_roll
    dy = dy_pitch + dy_roll
    
    return (dx, dy)


def adjust_search_window(
    base_size: int,
    motion_magnitude: float,
    scale_factor: float = 2.0,
    min_size: int = 11,
    max_size: int = 301
) -> int:
    """
    Increase search window for high motion, decrease for stable shots
    
    Args:
        base_size: Base search window size in pixels
        motion_magnitude: Motion magnitude from calculate_motion_magnitude()
        scale_factor: Multiplier for motion-based adjustment
        min_size: Minimum search window size
        max_size: Maximum search window size
    
    Returns:
        Adjusted search window size
    """
    # Convert motion magnitude to pixels
    # Rough approximation: 1 deg/s ≈ 10-20 pixels/frame at 30fps for typical focal length
    # This is a heuristic that works reasonably well
    pixels_per_deg_per_sec = 15.0  # Adjustable heuristic
    
    # Expected motion in pixels
    expected_motion_pixels = motion_magnitude * pixels_per_deg_per_sec / 30.0  # Assuming 30fps
    
    # Search window should be 2-3x expected motion for safety
    safety_factor = scale_factor
    adjusted_size = base_size + (expected_motion_pixels * safety_factor)
    
    # Clamp to min/max
    adjusted_size = max(min_size, min(max_size, int(adjusted_size)))
    
    return adjusted_size


def validate_track_consistency(
    track_motion: Tuple[float, float],
    imu_predicted_motion: Tuple[float, float],
    image_diagonal: float,
    threshold: float = 0.05
) -> bool:
    """
    Check if tracked feature motion matches IMU prediction
    
    Args:
        track_motion: (dx, dy) actual tracked displacement in pixels
        imu_predicted_motion: (dx, dy) IMU-predicted displacement in pixels
        image_diagonal: Diagonal length of image in pixels
        threshold: Maximum normalized error (0.05 = 5% of diagonal)
    
    Returns:
        True if track is consistent with IMU data, False otherwise
    """
    if image_diagonal == 0:
        return True  # Can't validate without image size
    
    # Calculate error distance
    dx_error = track_motion[0] - imu_predicted_motion[0]
    dy_error = track_motion[1] - imu_predicted_motion[1]
    error_distance = math.sqrt(dx_error * dx_error + dy_error * dy_error)
    
    # Normalize by image diagonal
    error_normalized = error_distance / image_diagonal
    
    # Check if within threshold
    is_valid = error_normalized < threshold
    
    return is_valid


def interpolate_lost_track(
    track_history: List[Tuple[int, Tuple[float, float]]],
    imu_data: IMUData,
    num_frames: int,
    focal_length: float,
    image_size: Tuple[int, int],
    fps: float
) -> List[Tuple[int, Tuple[float, float], bool]]:
    """
    Use IMU to fill gaps when visual tracking fails
    
    Args:
        track_history: List of (frame_number, (x, y)) tuples before gap
        imu_data: IMU data synchronized to frames
        num_frames: Number of frames to interpolate
        focal_length: Camera focal length in pixels
        image_size: (width, height) of image
        fps: Video frame rate
    
    Returns:
        List of (frame_number, (x, y), is_low_confidence) tuples
    """
    if not track_history:
        return []
    
    # Get last known position
    last_frame, last_pos = track_history[-1]
    
    interpolated = []
    time_delta = 1.0 / fps
    
    for i in range(1, num_frames + 1):
        frame_number = last_frame + i
        
        # Find IMU data for this frame
        if frame_number in imu_data.timestamps:
            frame_idx = imu_data.timestamps.index(frame_number)
            gyro = imu_data.gyro[frame_idx]
            
            # Predict displacement
            dx, dy = predict_feature_displacement(
                gyro,
                time_delta,
                focal_length,
                image_size
            )
            
            # Extrapolate position
            new_x = last_pos[0] + dx
            new_y = last_pos[1] + dy
            
            # Mark as low confidence
            interpolated.append((frame_number, (new_x, new_y), True))
        else:
            # No IMU data, use last position (very low confidence)
            interpolated.append((frame_number, last_pos, True))
    
    return interpolated


def adjust_detection_params(
    base_threshold: float,
    base_distance: int,
    motion_magnitude: float,
    imu_weight: float = 0.5
) -> dict:
    """
    Adjust feature detection parameters based on motion magnitude
    
    Args:
        base_threshold: Base detection threshold
        base_distance: Base minimum distance between features
        motion_magnitude: Motion magnitude from calculate_motion_magnitude()
        imu_weight: How much to trust IMU (0.0-1.0)
    
    Returns:
        Dictionary with adjusted 'threshold' and 'distance'
    """
    # For high motion: slightly lower threshold (more features needed)
    # but keep distance similar (features spread out more)
    
    # Motion-based adjustment factor
    # High motion (>10 deg/s) -> slightly lower threshold
    motion_factor = 1.0 - (min(motion_magnitude / 50.0, 0.2) * imu_weight)
    
    adjusted_threshold = base_threshold * motion_factor
    adjusted_distance = base_distance  # Keep distance same for now
    
    return {
        'threshold': max(0.001, adjusted_threshold),
        'distance': max(5, adjusted_distance)
    }


def get_imu_data_for_frame(
    imu_data: IMUData,
    frame_number: int
) -> Optional[Tuple[Tuple[float, float, float], Tuple[float, float, float]]]:
    """
    Get IMU data for a specific frame
    
    Args:
        imu_data: IMU data object
        frame_number: Frame number to get data for
    
    Returns:
        (gyro, accel) tuple or None if not available
    """
    if frame_number not in imu_data.timestamps:
        return None
    
    frame_idx = imu_data.timestamps.index(frame_number)
    
    if frame_idx < len(imu_data.gyro) and frame_idx < len(imu_data.accel):
        return (imu_data.gyro[frame_idx], imu_data.accel[frame_idx])
    
    return None


def extract_gravity_vector(
    imu_data: IMUData,
    start_frame: Optional[int] = None,
    end_frame: Optional[int] = None,
    motion_threshold: float = 0.5
) -> Optional[Tuple[float, float, float]]:
    """
    Extract gravity vector from accelerometer data
    
    Uses periods of low motion (low gyroscope activity) to estimate gravity direction.
    Averages accelerometer readings during these stable periods.
    
    Args:
        imu_data: IMU data object
        start_frame: First frame to analyze (None = first frame)
        end_frame: Last frame to analyze (None = last frame)
        motion_threshold: Maximum gyro magnitude (rad/s) to consider as "stable"
    
    Returns:
        Normalized gravity vector (x, y, z) in device frame, or None if insufficient data
    """
    if not imu_data.accel or not imu_data.gyro:
        return None
    
    if len(imu_data.timestamps) == 0:
        return None
    
    # Determine frame range
    if start_frame is None:
        start_frame = imu_data.timestamps[0]
    if end_frame is None:
        end_frame = imu_data.timestamps[-1]
    
    # Collect accelerometer readings during stable periods
    stable_accel_readings = []
    
    for i, frame_num in enumerate(imu_data.timestamps):
        if frame_num < start_frame or frame_num > end_frame:
            continue
        
        if i >= len(imu_data.gyro) or i >= len(imu_data.accel):
            continue
        
        # Check if this is a stable period (low motion)
        gyro = imu_data.gyro[i]
        gyro_magnitude = math.sqrt(gyro[0]**2 + gyro[1]**2 + gyro[2]**2)
        
        if gyro_magnitude < motion_threshold:
            # Low motion - accelerometer should be mostly gravity
            accel = imu_data.accel[i]
            stable_accel_readings.append(accel)
    
    if len(stable_accel_readings) < 10:
        # Not enough stable periods - try averaging all readings
        # (less accurate but better than nothing)
        for i in range(len(imu_data.accel)):
            if i < len(imu_data.timestamps):
                frame_num = imu_data.timestamps[i]
                if start_frame <= frame_num <= end_frame:
                    stable_accel_readings.append(imu_data.accel[i])
    
    if len(stable_accel_readings) == 0:
        return None
    
    # Average the accelerometer readings
    avg_x = sum(a[0] for a in stable_accel_readings) / len(stable_accel_readings)
    avg_y = sum(a[1] for a in stable_accel_readings) / len(stable_accel_readings)
    avg_z = sum(a[2] for a in stable_accel_readings) / len(stable_accel_readings)
    
    # Normalize to get direction
    magnitude = math.sqrt(avg_x**2 + avg_y**2 + avg_z**2)
    if magnitude < 0.1:  # Too small, probably invalid
        return None
    
    gravity = (avg_x / magnitude, avg_y / magnitude, avg_z / magnitude)
    
    return gravity


def extract_magnetometer_heading(
    imu_data: IMUData,
    start_frame: Optional[int] = None,
    end_frame: Optional[int] = None
) -> Optional[Tuple[float, float, float]]:
    """
    Extract magnetometer heading (north direction) from IMU data
    
    Args:
        imu_data: IMU data object
        start_frame: First frame to analyze (None = first frame)
        end_frame: Last frame to analyze (None = last frame)
    
    Returns:
        Normalized magnetometer vector (x, y, z) in device frame, or None if not available
    """
    if not imu_data.mag or len(imu_data.mag) == 0:
        return None
    
    if len(imu_data.timestamps) == 0:
        return None
    
    # Determine frame range
    if start_frame is None:
        start_frame = imu_data.timestamps[0]
    if end_frame is None:
        end_frame = imu_data.timestamps[-1]
    
    # Average magnetometer readings
    mag_readings = []
    
    for i, frame_num in enumerate(imu_data.timestamps):
        if frame_num < start_frame or frame_num > end_frame:
            continue
        
        if i < len(imu_data.mag):
            mag_readings.append(imu_data.mag[i])
    
    if len(mag_readings) == 0:
        return None
    
    # Average the magnetometer readings
    avg_x = sum(m[0] for m in mag_readings) / len(mag_readings)
    avg_y = sum(m[1] for m in mag_readings) / len(mag_readings)
    avg_z = sum(m[2] for m in mag_readings) / len(mag_readings)
    
    # Normalize to get direction
    magnitude = math.sqrt(avg_x**2 + avg_y**2 + avg_z**2)
    if magnitude < 0.1:  # Too small, probably invalid
        return None
    
    heading = (avg_x / magnitude, avg_y / magnitude, avg_z / magnitude)
    
    return heading

