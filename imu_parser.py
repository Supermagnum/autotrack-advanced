# SPDX-FileCopyrightText: 2024 Blender Foundation
#
# SPDX-License-Identifier: GPL-2.0-or-later

"""
IMU Data Parser Module
Supports OpenCamera-Sensors CSV and CAMM (Camera Motion Metadata) formats
"""

import csv
import struct
import os
import math
from typing import Dict, List, Tuple, Optional, Any
from collections import defaultdict


class IMUData:
    """Container for IMU data synchronized to video frames"""
    
    def __init__(self):
        self.timestamps: List[int] = []  # Frame numbers
        self.gyro: List[Tuple[float, float, float]] = []  # rad/s
        self.accel: List[Tuple[float, float, float]] = []  # m/s²
        self.mag: List[Tuple[float, float, float]] = []  # µT (optional)
        self.sample_rate: float = 0.0  # Hz
        self.source_file: str = ""
        self.format: str = ""  # "opencamera" or "camm"
        self.sync_status: str = "not_synced"
        self.frame_start_offset: float = 0.0  # Offset in seconds from video start


def parse_opencamera_csv(filepath: str) -> Dict[str, Any]:
    """
    Parse OpenCamera-Sensors CSV format
    
    Supports two formats:
    1. Combined format: timestamp(ms), sensor_type, x, y, z
    2. Separate files: x, y, z, timestamp(ns) - one file per sensor
    
    Sensor types: gyroscope, accelerometer, magnetometer
    """
    data = {
        'gyro': [],
        'accel': [],
        'mag': [],
        'timestamps': []
    }
    
    timestamps_set = set()
    
    try:
        with open(filepath, 'r', encoding='utf-8') as f:
            # Read all lines first to detect format
            lines = f.readlines()
            if not lines:
                raise ValueError("CSV file is empty")
            
            # Skip header if present (check if first line looks like header)
            start_idx = 0
            if lines and (lines[0].strip().lower().startswith('timestamp') or 
                         lines[0].strip().lower().startswith('x,y,z')):
                start_idx = 1
            
            if start_idx >= len(lines):
                raise ValueError("CSV file has no data rows")
            
            # Detect format from first data row
            first_row = lines[start_idx].strip().split(',')
            if len(first_row) < 4:
                raise ValueError(f"CSV file has invalid format: expected at least 4 columns, got {len(first_row)}")
            
            # Check if it's the combined format (5 columns: timestamp, type, x, y, z)
            # or separate format (4 columns: x, y, z, timestamp)
            if len(first_row) >= 5:
                # Combined format: timestamp(ms), sensor_type, x, y, z
                for line in lines[start_idx:]:
                    row = line.strip().split(',')
                    if len(row) < 5:
                        continue
                    
                    try:
                        timestamp_ms = float(row[0])
                        sensor_type = row[1].strip().lower()
                        x = float(row[2])
                        y = float(row[3])
                        z = float(row[4])
                        
                        timestamps_set.add(timestamp_ms)
                        
                        if 'gyro' in sensor_type or sensor_type == 'gyroscope':
                            data['gyro'].append((timestamp_ms, (x, y, z)))
                        elif 'accel' in sensor_type or sensor_type == 'accelerometer':
                            data['accel'].append((timestamp_ms, (x, y, z)))
                        elif 'mag' in sensor_type or sensor_type == 'magnetometer':
                            data['mag'].append((timestamp_ms, (x, y, z)))
                    except (ValueError, IndexError) as e:
                        print(f"Warning: Skipping invalid row in CSV: {row}, error: {e}")
                        continue
            elif len(first_row) >= 4:
                # Separate format: x, y, z, timestamp(ns)
                # Timestamp is in nanoseconds, convert to milliseconds
                for line in lines[start_idx:]:
                    row = line.strip().split(',')
                    if len(row) < 4:
                        continue
                    
                    try:
                        x = float(row[0])
                        y = float(row[1])
                        z = float(row[2])
                        timestamp_ns = float(row[3])
                        timestamp_ms = timestamp_ns / 1_000_000.0  # Convert ns to ms
                        
                        timestamps_set.add(timestamp_ms)
                        
                        # Determine sensor type from filename
                        filename_lower = os.path.basename(filepath).lower()
                        if 'gyro' in filename_lower:
                            data['gyro'].append((timestamp_ms, (x, y, z)))
                        elif 'accel' in filename_lower:
                            data['accel'].append((timestamp_ms, (x, y, z)))
                        elif 'mag' in filename_lower or 'magnetic' in filename_lower:
                            data['mag'].append((timestamp_ms, (x, y, z)))
                    except (ValueError, IndexError) as e:
                        print(f"Warning: Skipping invalid row in CSV: {row}, error: {e}")
                        continue
            else:
                raise ValueError(f"Unsupported CSV format: expected 4 or 5 columns, got {len(first_row)}")
        
        # Sort by timestamp
        data['gyro'].sort(key=lambda x: x[0])
        data['accel'].sort(key=lambda x: x[0])
        data['mag'].sort(key=lambda x: x[0])
        data['timestamps'] = sorted(timestamps_set)
        
        return data
        
    except Exception as e:
        raise ValueError(f"Failed to parse OpenCamera CSV: {e}")


def parse_camm_from_mp4(filepath: str) -> Dict[str, Any]:
    """
    Parse CAMM (Camera Motion Metadata) from MP4 file
    
    CAMM is stored in a metadata track in the MP4 container.
    Types: 2 (gyro), 3 (accel), 6 (combined), 7 (magnetometer)
    
    Note: This is a simplified parser. For full CAMM support,
    consider using ffmpeg to extract the metadata track first.
    """
    data = {
        'gyro': [],
        'accel': [],
        'mag': [],
        'timestamps': []
    }
    
    timestamps_set = set()
    
    try:
        # Try to read CAMM data from MP4
        # This is a basic implementation - full CAMM parsing requires
        # proper MP4 atom parsing (moov, trak, mdia atoms)
        
        with open(filepath, 'rb') as f:
            # Look for CAMM metadata
            # CAMM is typically in a 'camm' track or metadata box
            # For now, we'll provide a structure that can be extended
            
            # Read file to find CAMM boxes
            file_size = os.path.getsize(filepath)
            f.seek(0)
            
            # Search for CAMM signature (simplified approach)
            # Real implementation should parse MP4 structure properly
            buffer = f.read(min(1024 * 1024, file_size))  # Read first MB
            
            # CAMM data format (simplified):
            # Each sample: [timestamp_ns (uint64), type (uint8), data...]
            # This is a placeholder - full implementation needs proper MP4 parsing
            
            print("Warning: Full CAMM parsing requires MP4 atom parsing.")
            print("Consider using ffmpeg to extract CAMM data first:")
            print(f"  ffmpeg -i {filepath} -f camm -c copy output.camm")
            
            # Return empty structure - user should extract CAMM first
            return data
            
    except Exception as e:
        raise ValueError(f"Failed to parse CAMM from MP4: {e}")


def parse_camm_binary(filepath: str) -> Dict[str, Any]:
    """
    Parse extracted CAMM binary file
    
    CAMM format (per sample):
    - timestamp_ns: uint64 (nanoseconds)
    - type: uint8 (2=gyro, 3=accel, 6=combined, 7=mag)
    - For gyro/accel: x, y, z as float32
    - For combined: gyro (x,y,z) + accel (x,y,z) as float32
    """
    data = {
        'gyro': [],
        'accel': [],
        'mag': [],
        'timestamps': []
    }
    
    timestamps_set = set()
    
    try:
        with open(filepath, 'rb') as f:
            while True:
                # Read timestamp (uint64, 8 bytes)
                timestamp_bytes = f.read(8)
                if len(timestamp_bytes) < 8:
                    break
                
                timestamp_ns = struct.unpack('>Q', timestamp_bytes)[0]
                timestamp_ms = timestamp_ns / 1_000_000.0  # Convert to ms
                timestamps_set.add(timestamp_ms)
                
                # Read type (uint8, 1 byte)
                type_bytes = f.read(1)
                if len(type_bytes) < 1:
                    break
                
                sensor_type = struct.unpack('B', type_bytes)[0]
                
                # Read data based on type
                if sensor_type == 2:  # Gyro
                    xyz_bytes = f.read(12)  # 3 * float32
                    if len(xyz_bytes) == 12:
                        x, y, z = struct.unpack('>fff', xyz_bytes)
                        data['gyro'].append((timestamp_ms, (x, y, z)))
                
                elif sensor_type == 3:  # Accel
                    xyz_bytes = f.read(12)  # 3 * float32
                    if len(xyz_bytes) == 12:
                        x, y, z = struct.unpack('>fff', xyz_bytes)
                        data['accel'].append((timestamp_ms, (x, y, z)))
                
                elif sensor_type == 6:  # Combined (gyro + accel)
                    gyro_bytes = f.read(12)  # gyro xyz
                    accel_bytes = f.read(12)  # accel xyz
                    if len(gyro_bytes) == 12 and len(accel_bytes) == 12:
                        gx, gy, gz = struct.unpack('>fff', gyro_bytes)
                        ax, ay, az = struct.unpack('>fff', accel_bytes)
                        data['gyro'].append((timestamp_ms, (gx, gy, gz)))
                        data['accel'].append((timestamp_ms, (ax, ay, az)))
                
                elif sensor_type == 7:  # Magnetometer
                    xyz_bytes = f.read(12)  # 3 * float32
                    if len(xyz_bytes) == 12:
                        x, y, z = struct.unpack('>fff', xyz_bytes)
                        data['mag'].append((timestamp_ms, (x, y, z)))
        
        # Sort by timestamp
        data['gyro'].sort(key=lambda x: x[0])
        data['accel'].sort(key=lambda x: x[0])
        data['mag'].sort(key=lambda x: x[0])
        data['timestamps'] = sorted(timestamps_set)
        
        return data
        
    except Exception as e:
        raise ValueError(f"Failed to parse CAMM binary: {e}")


def interpolate_imu_to_frames(
    raw_data: Dict[str, Any],
    video_fps: float,
    video_start_frame: int,
    video_duration_frames: int,
    frame_start_offset: float = 0.0
) -> IMUData:
    """
    Interpolate IMU data to match video frame timestamps
    
    Args:
        raw_data: Parsed IMU data with timestamps in ms
        video_fps: Video frame rate
        video_start_frame: Starting frame number
        video_duration_frames: Number of frames in video
        frame_start_offset: Offset in seconds from video start to IMU start
    
    Returns:
        IMUData object with per-frame interpolated values
    """
    imu = IMUData()
    
    if not raw_data['timestamps']:
        raise ValueError("No IMU timestamps found")
    
    # Calculate sample rate from data
    if len(raw_data['timestamps']) > 1:
        time_span = (raw_data['timestamps'][-1] - raw_data['timestamps'][0]) / 1000.0  # seconds
        imu.sample_rate = len(raw_data['timestamps']) / time_span if time_span > 0 else 0
    else:
        imu.sample_rate = 0
    
    # Warn if sample rate is too low
    if imu.sample_rate > 0 and imu.sample_rate < 30:
        print(f"Warning: IMU sample rate ({imu.sample_rate:.1f} Hz) is below 30 Hz")
    
    # Convert frame numbers to timestamps (ms)
    frame_time_ms = 1000.0 / video_fps
    
    # Find first IMU timestamp
    first_imu_time = raw_data['timestamps'][0]
    
    # Generate frame timestamps
    for frame_idx in range(video_duration_frames):
        frame_number = video_start_frame + frame_idx
        # Video frame time (ms) + offset
        frame_time_ms_abs = (frame_idx * frame_time_ms) + (frame_start_offset * 1000.0)
        
        # Interpolate gyro
        gyro_val = _interpolate_sensor(
            raw_data['gyro'],
            frame_time_ms_abs,
            first_imu_time
        )
        
        # Interpolate accel
        accel_val = _interpolate_sensor(
            raw_data['accel'],
            frame_time_ms_abs,
            first_imu_time
        )
        
        # Interpolate mag (optional)
        mag_val = _interpolate_sensor(
            raw_data['mag'],
            frame_time_ms_abs,
            first_imu_time
        )
        
        if gyro_val is not None and accel_val is not None:
            imu.timestamps.append(frame_number)
            imu.gyro.append(gyro_val)
            imu.accel.append(accel_val)
            if mag_val is not None:
                imu.mag.append(mag_val)
            else:
                imu.mag.append((0.0, 0.0, 0.0))
    
    # Determine sync status
    if imu.timestamps:
        imu.sync_status = "synced"
    else:
        imu.sync_status = "no_overlap"
    
    return imu


def _interpolate_sensor(
    sensor_data: List[Tuple[float, Tuple[float, float, float]]],
    target_time_ms: float,
    first_imu_time: float
) -> Optional[Tuple[float, float, float]]:
    """
    Linear interpolation of sensor data to target timestamp
    
    Args:
        sensor_data: List of (timestamp_ms, (x, y, z)) tuples
        target_time_ms: Target timestamp in ms
        first_imu_time: First IMU timestamp for reference
    
    Returns:
        Interpolated (x, y, z) tuple or None if out of range
    """
    if not sensor_data:
        return None
    
    # Adjust target time relative to first IMU timestamp
    adjusted_time = target_time_ms - first_imu_time
    
    # Find surrounding samples
    for i in range(len(sensor_data) - 1):
        t1, val1 = sensor_data[i]
        t2, val2 = sensor_data[i + 1]
        
        if t1 <= adjusted_time <= t2:
            # Linear interpolation
            if t2 == t1:
                return val1
            
            alpha = (adjusted_time - t1) / (t2 - t1)
            x = val1[0] * (1 - alpha) + val2[0] * alpha
            y = val1[1] * (1 - alpha) + val2[1] * alpha
            z = val1[2] * (1 - alpha) + val2[2] * alpha
            return (x, y, z)
    
    # Extrapolate if before first sample
    if adjusted_time < sensor_data[0][0]:
        return sensor_data[0][1]
    
    # Extrapolate if after last sample
    if adjusted_time > sensor_data[-1][0]:
        return sensor_data[-1][1]
    
    return None


def import_imu_data_from_directory(directory: str, video_fps: float, video_start_frame: int,
                                 video_duration_frames: int, frame_start_offset: float = 0.0) -> IMUData:
    """
    Import IMU data from OpenCamera directory with separate CSV files
    
    Looks for files matching patterns:
    - *_gyro.csv
    - *_accel.csv or *_accelerometer.csv
    - *_magnetic.csv or *_mag.csv or *_magnetometer.csv
    
    Args:
        directory: Path to directory containing sensor CSV files
        video_fps: Video frame rate
        video_start_frame: Starting frame number
        video_duration_frames: Number of frames in video
        frame_start_offset: Offset in seconds from video start to IMU start
    
    Returns:
        IMUData object synchronized to video frames
    """
    if not os.path.isdir(directory):
        raise ValueError(f"Not a directory: {directory}")
    
    # Find sensor files
    files = os.listdir(directory)
    gyro_file = None
    accel_file = None
    mag_file = None
    
    for f in files:
        f_lower = f.lower()
        if 'gyro' in f_lower and f_lower.endswith('.csv'):
            gyro_file = os.path.join(directory, f)
        elif ('accel' in f_lower or 'accelerometer' in f_lower) and f_lower.endswith('.csv'):
            accel_file = os.path.join(directory, f)
        elif ('mag' in f_lower or 'magnetic' in f_lower or 'magnetometer' in f_lower) and f_lower.endswith('.csv'):
            mag_file = os.path.join(directory, f)
    
    if not gyro_file and not accel_file:
        raise ValueError(f"No sensor files found in directory: {directory}")
    
    # Combine data from all sensor files
    combined_data = {
        'gyro': [],
        'accel': [],
        'mag': [],
        'timestamps': set()
    }
    
    if gyro_file:
        gyro_data = parse_opencamera_csv(gyro_file)
        combined_data['gyro'].extend(gyro_data['gyro'])
        combined_data['timestamps'].update([t for t, _ in gyro_data['gyro']])
    
    if accel_file:
        accel_data = parse_opencamera_csv(accel_file)
        combined_data['accel'].extend(accel_data['accel'])
        combined_data['timestamps'].update([t for t, _ in accel_data['accel']])
    
    if mag_file:
        mag_data = parse_opencamera_csv(mag_file)
        combined_data['mag'].extend(mag_data['mag'])
        combined_data['timestamps'].update([t for t, _ in mag_data['mag']])
    
    # Convert timestamps set to sorted list
    combined_data['timestamps'] = sorted(combined_data['timestamps'])
    
    # Interpolate to video frames
    imu = interpolate_imu_to_frames(
        combined_data,
        video_fps,
        video_start_frame,
        video_duration_frames,
        frame_start_offset
    )
    imu.source_file = directory
    imu.format = "opencamera_directory"
    
    return imu


def import_imu_data(filepath: str, video_fps: float, video_start_frame: int, 
                   video_duration_frames: int, frame_start_offset: float = 0.0) -> IMUData:
    """
    Main import function - auto-detects format and parses IMU data
    
    Args:
        filepath: Path to CSV, CAMM file, or directory containing separate CSV files
        video_fps: Video frame rate
        video_start_frame: Starting frame number
        video_duration_frames: Number of frames in video
        frame_start_offset: Offset in seconds from video start to IMU start
    
    Returns:
        IMUData object synchronized to video frames
    """
    filepath_lower = filepath.lower()
    imu = IMUData()
    imu.source_file = filepath
    
    try:
        # Check if it's a directory (OpenCamera separate files format)
        if os.path.isdir(filepath):
            return import_imu_data_from_directory(
                filepath,
                video_fps,
                video_start_frame,
                video_duration_frames,
                frame_start_offset
            )
        
        if filepath_lower.endswith('.csv'):
            # OpenCamera CSV format (single file)
            raw_data = parse_opencamera_csv(filepath)
            imu.format = "opencamera"
            
        elif filepath_lower.endswith('.camm'):
            # Extracted CAMM binary
            raw_data = parse_camm_binary(filepath)
            imu.format = "camm"
            
        elif filepath_lower.endswith('.mp4'):
            # Try to parse CAMM from MP4 (may not work fully)
            raw_data = parse_camm_from_mp4(filepath)
            imu.format = "camm"
            if not raw_data['timestamps']:
                raise ValueError(
                    "Could not extract CAMM from MP4. "
                    "Please extract CAMM data first using:\n"
                    f"  ffmpeg -i {filepath} -f camm -c copy output.camm"
                )
        else:
            raise ValueError(f"Unsupported file format: {filepath}")
        
        # Interpolate to video frames
        imu = interpolate_imu_to_frames(
            raw_data,
            video_fps,
            video_start_frame,
            video_duration_frames,
            frame_start_offset
        )
        imu.source_file = filepath
        imu.format = imu.format
        
        return imu
        
    except Exception as e:
        raise ValueError(f"Failed to import IMU data: {e}")

