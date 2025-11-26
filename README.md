# Auto-Track Addon for Blender

Version 2.0.0 - Motion Tracking Automation with IMU Support

## Overview

The Auto-Track addon enhances Blender's motion tracking capabilities by automating feature detection and tracking, with advanced IMU (Inertial Measurement Unit) data integration for improved tracking quality on challenging footage such as aerial shots over water, handheld footage, and scenes with poor feature contrast.

## Features

### Core Auto-Tracking
- Automatic feature detection at configurable intervals
- Forward tracking with automatic filtering
- Short track removal
- Overlapping track filtering
- Configurable detection parameters

### IMU Data Integration
- Support for OpenCamera-Sensors CSV format
- Support for CAMM (Camera Motion Metadata) format
- Automatic frame synchronization
- IMU-assisted feature detection (motion-adaptive parameters)
- Dynamic search window adjustment based on motion magnitude
- IMU-based track validation
- Distance-aware motion prediction (parallax correction)
- IMU-based plane orientation

### Advanced Features
- Per-track distance setting (up to 6 tracks)
- Coordinate system transformations
- Gravity vector extraction for plane orientation
- Magnetometer heading extraction (optional north alignment)

## Installation

1. Download the addon zip file: `add-on-auto-track-v2.0.0.zip`
2. Open Blender
3. Go to Edit > Preferences > Add-ons
4. Click "Install..." and select the zip file
5. Enable the "Auto-tracking" addon
6. The addon will appear in the Clip Editor's Tools panel under the "Auto-track" category

## Requirements

- Blender 4.2.0 or later
- Python modules (included with Blender):
  - csv
  - struct
  - math
  - mathutils

## Basic Usage

### Standard Auto-Tracking (Without IMU)

1. Open a video clip in the Clip Editor
2. Go to the Tools panel (T key) and find the "Auto-track" category
3. In the "Auto-track" panel, click "Autotrack"
4. The addon will automatically:
   - Detect features every N frames (configurable)
   - Track features forward
   - Filter short and overlapping tracks

### Settings

- **Rate**: Detect new features every X frames (default: 30)
- **Feature Detection Settings**:
  - Margin: Distance from edge (pixels)
  - Threshold: Minimum feature quality (0.001-1.0)
  - Distance: Minimum distance between features (pixels)
  - Placement: Where to detect features (Whole Frame, Inside/Outside Grease Pencil)

- **Filter Settings**:
  - Threshold: Filter strictness (lower = more strict)
  - Minimum Track Time: Minimum frames a track must exist

## IMU Data Usage

### Supported Formats

#### OpenCamera-Sensors CSV
- Separate files per sensor: `*_gyro.csv`, `*_accel.csv`, `*_magnetic.csv`
- Format: `x, y, z, timestamp(ns)` (4 columns, no header)
- Or combined format: `timestamp(ms), sensor_type, x, y, z` (5 columns)

#### CAMM (Camera Motion Metadata)
- Binary CAMM files (`.camm`)
- Extracted from MP4 using: `ffmpeg -i video.mp4 -f camm -c copy output.camm`
- Supports gyro, accelerometer, and magnetometer data

### Importing IMU Data

1. In the Clip Editor, go to the "IMU Settings" panel
2. Click "Import IMU Data"
3. Select either:
   - A directory containing OpenCamera CSV files (for separate sensor files)
   - A single CSV file (for combined format)
   - A CAMM file
4. The addon will:
   - Parse the IMU data
   - Synchronize with video frame rate
   - Display import status (samples, frames, sample rate)

### IMU-Assisted Tracking

Once IMU data is loaded:

1. Enable "Use IMU Data" checkbox
2. Configure IMU features:
   - **IMU-Assisted Detection**: Adjusts detection parameters based on motion
   - **IMU Track Validation**: Filters tracks inconsistent with IMU predictions
   - **IMU Gap Interpolation**: Uses IMU to fill tracking gaps (experimental)
   - **IMU Weight**: How much to trust IMU vs vision (0.0 = vision only, 1.0 = full IMU)
   - **Frame Offset**: Time offset between video and IMU start (seconds)
   - **Coordinate Transform**: Transform between device and Blender coordinate systems

3. Run autotracking as normal - IMU features will be applied automatically

### Track Distance Setting

For improved validation accuracy on objects at known distances:

1. Complete tracking
2. Select 1-6 tracks in the Clip Editor
3. In IMU Settings panel, click "Set Distance for X Track(s)"
4. Enter distance in meters (e.g., 50 for 50 meters away)
5. Run "Validate Tracks with IMU" - validation will use distance-aware predictions

### IMU Track Validation

After tracking completes:

1. Ensure "IMU Track Validation" is enabled
2. Click "Validate Tracks with IMU"
3. The addon will:
   - Compare tracked motion with IMU-predicted motion
   - Remove tracks with >30% inconsistent frames
   - Report how many tracks were removed

### Plane Orientation from IMU

To automatically orient a ground plane using IMU gravity data:

1. Import IMU data and ensure it's loaded
2. Track and solve camera (optional but recommended)
3. Switch to 3D Viewport
4. Create or select a mesh object (Add > Mesh > Plane)
5. In IMU Settings panel, click "Orient Plane from IMU"
6. In the dialog:
   - Adjust "Motion Threshold" (default: 0.5 rad/s) - lower values require more stable periods
   - Optionally enable "Use Magnetometer" for north alignment
7. Click OK - the plane will be oriented with gravity (normal pointing up)

## Workflow Examples

### Aerial Footage Over Water

1. Record video with OpenCamera app (enables sensor logging)
2. Import video into Blender
3. Import IMU data from OpenCamera directory
4. Enable IMU features:
   - IMU-Assisted Detection: ON
   - IMU Track Validation: ON
   - IMU Weight: 0.6-0.8 (higher for challenging footage)
5. Run autotracking
6. After tracking, validate tracks with IMU
7. Solve camera
8. Create ground plane and orient using IMU gravity

### Handheld Footage

1. Import video and IMU data
2. Enable IMU-Assisted Detection
3. Set IMU Weight to 0.4-0.6 (moderate trust)
4. Run autotracking
5. Validate tracks if needed

### Mixed-Depth Scene

1. Track footage normally
2. Select tracks on known objects (up to 6)
3. Set distances for these tracks
4. Run IMU validation - tracks will be validated with distance-aware predictions

## Coordinate Systems

The addon supports transformations between different coordinate systems:

- **Device to Blender**: Converts from device IMU frame (+X right, +Y up, +Z forward) to Blender frame (+X right, +Y up, -Z forward)
- **Device to OpenCV**: Converts to OpenCV frame (+X right, +Y down, +Z forward)
- **Blender to OpenCV**: Converts between Blender and OpenCV frames
- **None**: No transformation (use if data is already in correct frame)

Select the appropriate transform based on your IMU data source.

## Technical Details

### Motion Prediction

The addon predicts feature displacement using:
- Gyroscope angular velocity
- Time delta between frames
- Camera focal length
- Image size
- Optional: Object distance (for parallax correction)

### Gravity Extraction

Gravity vector is extracted by:
- Identifying stable periods (low gyro activity)
- Averaging accelerometer readings during stable periods
- Filtering out motion acceleration
- Normalizing to get direction

### Track Validation

Tracks are validated by:
- Comparing tracked pixel displacement with IMU-predicted displacement
- Calculating normalized error (error / image diagonal)
- Removing tracks with error rate >30% (configurable via IMU weight)

## Troubleshooting

### IMU Import Fails

- **"Unsupported file format"**: Ensure you're selecting a directory (for OpenCamera separate files) or a valid CSV/CAMM file
- **"No IMU timestamps found"**: Check that CSV files contain valid data with timestamps
- **"Sample rate too low"**: Warning if IMU sample rate <30Hz - may still work but less accurate

### Tracking Issues

- **Too few features detected**: Lower the detection threshold
- **Features too close together**: Increase the distance parameter
- **Tracks fail quickly**: Increase search window size in Tracking Settings
- **Poor tracking on high-motion footage**: Enable IMU-Assisted Detection and increase IMU Weight

### Plane Orientation Issues

- **Plane doesn't orient correctly**: 
  - Check coordinate transform setting
  - Adjust motion threshold (lower = requires more stable periods)
  - Ensure IMU data contains accelerometer readings
- **"Could not extract gravity vector"**: 
  - Footage may be too dynamic (all periods have motion)
  - Try increasing motion threshold
  - Check that accelerometer data is present

### General Tips

- For best results, use IMU data recorded at 100Hz or higher
- Ensure video and IMU timestamps are synchronized (use Frame Offset if needed)
- Start with lower IMU Weight (0.3-0.5) and increase if needed
- Distance setting is optional but improves accuracy for known objects
- Plane orientation works best with relatively stable footage (some stationary periods)

## File Structure

```
add-on-auto-track-v2.0.0/
├── __init__.py              # Main addon file
├── imu_parser.py            # IMU data parsing (CSV, CAMM)
├── imu_integration.py       # IMU algorithms and calculations
├── coordinate_systems.py    # Coordinate transformations
├── blender_manifest.toml    # Addon metadata
└── README.md                # This file
```

## License

GPL-2.0-or-later

## Credits

- Original auto-tracker by Miika Puustinen
- Re-written by mcd1992
- IMU support added in version 2.0.0

## Support

For issues, feature requests, or contributions, please refer to the addon's repository or contact the maintainer.

## Version History

### Version 2.0.0
- Added IMU data support (OpenCamera CSV, CAMM)
- IMU-assisted feature detection
- IMU-based track validation
- Distance-aware motion prediction
- IMU-based plane orientation
- Coordinate system transformations

### Version 1.0.0
- Initial release
- Basic auto-tracking functionality
- Feature detection and filtering

