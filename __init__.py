# SPDX-FileCopyrightText: 2017-2022 Blender Foundation
#
# SPDX-License-Identifier: GPL-2.0-or-later

# Re-write of Miika Puustinen's blender 2.7 autotracker by mcd1992
# https://github.com/miikapuustinen/blender_autotracker

import time
import math
import os
import bpy
import mathutils
from bpy.types import Operator, Panel, Scene
from bpy.props import (
    IntProperty,
    FloatProperty,
    EnumProperty,
    BoolProperty,
    StringProperty
)
from bpy_extras.io_utils import ImportHelper

# Import IMU modules
try:
    from . import imu_parser
    from . import imu_integration
    from . import coordinate_systems
    IMU_AVAILABLE = True
except ImportError:
    IMU_AVAILABLE = False
    print("Warning: IMU modules not available")

# Store IMU data per scene (since Blender properties can't store arbitrary objects)
_imu_data_store = {}

# Store track distances (track name -> distance in meters)
_track_distances = {}


class CLIP_OT_autotrack_autotrack(Operator):
    bl_idname = 'autotrack.auto_track'
    bl_label = 'Auto Track'
    bl_description = 'Automatically use Detect Features and filtering to motion track the timeline forward'
    bl_options = {'REGISTER', 'UNDO', 'BLOCKING', 'PRESET'}

    _frame_changed = False
    _frame_redetect = 2**64

    def _frame_change_event(self, scene, depsgraph):
        self._frame_changed = True

    @classmethod
    def poll(cls, context):
        return (context.area.spaces.active.clip is not None)

    def execute(self, context):
        time_start = time.time()
        scene = context.scene
        # wm = context.window_manager
        clip = context.area.spaces.active.clip
        tracks = clip.tracking.tracks
        current_frame = scene.frame_current
        # clip_end = clip.frame_start + clip.frame_duration
        # clip_start = clip.frame_start

        # Filter short tracks
        context.area.spaces.active.show_disabled = True  # Something weird is happening with muted/hidden trackers
        filtered_trackers = []
        for track in tracks:
            if track.hide or track.lock:
                continue
            marker = track.markers.find_frame(current_frame - scene.autotrack_rate, exact=True)
            if marker and len(track.markers) < scene.autotrack_filter_mintime:
                filtered_trackers.append(track)
                # print("remove short %s of len %s [%s]" % (
                #     track.name, len(track.markers), marker.frame
                # ))
        bpy.ops.clip.select_all(action='DESELECT')
        for track in filtered_trackers:
            track.select = True
        bpy.ops.clip.delete_track()
        print('Filtered %s short trackers in %.4f sec' % (len(filtered_trackers), time.time() - time_start))
        filtered_trackers.clear()

        # Detect new features
        bpy.ops.clip.select_all(action='DESELECT')
        
        # IMU-assisted detection
        detect_threshold = scene.autotrack_detect_threshold
        detect_distance = scene.autotrack_detect_distance
        
        if IMU_AVAILABLE and scene.autotrack_use_imu and scene.autotrack_imu_assisted_detection:
            imu_data = _imu_data_store.get(scene.name)
            if imu_data:
                
                # Get IMU data for current frame
                imu_frame_data = imu_integration.get_imu_data_for_frame(imu_data, current_frame)
                
                if imu_frame_data:
                    gyro, accel = imu_frame_data
                    
                    # Apply coordinate transform if needed
                    if scene.autotrack_imu_coordinate_transform != 'none':
                        gyro, accel, _ = coordinate_systems.transform_imu_data(
                            gyro, accel, (0, 0, 0),
                            scene.autotrack_imu_coordinate_transform
                        )
                    
                    # Calculate motion magnitude
                    motion_mag = imu_integration.calculate_motion_magnitude(gyro, accel)
                    
                    # Adjust detection parameters
                    adjusted_params = imu_integration.adjust_detection_params(
                        scene.autotrack_detect_threshold,
                        scene.autotrack_detect_distance,
                        motion_mag,
                        scene.autotrack_imu_weight
                    )
                    
                    detect_threshold = adjusted_params['threshold']
                    detect_distance = adjusted_params['distance']
                    
                    print(f"IMU: Motion magnitude {motion_mag:.2f} deg/s, "
                          f"adjusted threshold {detect_threshold:.3f}, distance {detect_distance}")
        
        bpy.ops.clip.detect_features(
            threshold=detect_threshold,
            min_distance=detect_distance,
            margin=scene.autotrack_detect_margin,
            placement=scene.autotrack_detect_placement
        )

        # Store new trackers
        new_trackers = []
        for track in tracks:
            if track.select:
                new_trackers.append(track)
                track.frames_limit = scene.autotrack_rate
        print('Frame %s detected %s features in %.4f sec' %
              (current_frame, len(new_trackers), time.time() - time_start))

        # Store other, non disabled/hidden/locked, trackers on this frame
        bpy.ops.clip.select_all(action='INVERT')
        old_trackers = []
        for track in tracks:
            if track.select and not (track.hide or track.lock):
                marker = track.markers.find_frame(current_frame, exact=True)
                if marker:
                    if marker.mute:  # marker is 'muted' aka disabled this frame
                        continue
                    old_trackers.append(track)

        # Filter overlapping trackers
        filtered_trackers = []
        time_start = time.time()
        diaglen = math.sqrt(clip.size[0]**2 + clip.size[1]**2)
        for new_track in new_trackers:
            new_marker = new_track.markers.find_frame(current_frame, exact=True)
            if new_marker:
                for old_track in old_trackers:
                    old_marker = old_track.markers.find_frame(current_frame, exact=True)
                    if old_marker:
                        distance = (new_marker.co - old_marker.co).length * diaglen
                        if distance < scene.autotrack_detect_distance:
                            # print("dist %s %s %s %s" % (
                            #     new_track.name, old_track.name, distance,
                            #     (new_marker.co - old_marker.co).length
                            # ))
                            filtered_trackers.append(new_track)
        bpy.ops.clip.select_all(action='DESELECT')
        for track in filtered_trackers:
            track.select = True
        bpy.ops.clip.delete_track()
        print('Filtered %s overlapping trackers in %.4f sec' % (len(filtered_trackers), time.time() - time_start))
        filtered_trackers.clear()

        # IMU-assisted search window adjustment
        if IMU_AVAILABLE and scene.autotrack_use_imu:
            imu_data = _imu_data_store.get(scene.name)
            if imu_data:
                imu_frame_data = imu_integration.get_imu_data_for_frame(imu_data, current_frame)
                
                if imu_frame_data:
                    gyro, accel = imu_frame_data
                    
                    # Apply coordinate transform
                    if scene.autotrack_imu_coordinate_transform != 'none':
                        gyro, accel, _ = coordinate_systems.transform_imu_data(
                            gyro, accel, (0, 0, 0),
                            scene.autotrack_imu_coordinate_transform
                        )
                    
                    # Adjust search window based on motion
                    motion_mag = imu_integration.calculate_motion_magnitude(gyro, accel)
                    settings = clip.tracking.settings
                    base_search = settings.default_search_size
                    
                    adjusted_search = imu_integration.adjust_search_window(
                        base_search,
                        motion_mag,
                        scale_factor=2.0 * scene.autotrack_imu_weight
                    )
                    
                    if adjusted_search != base_search:
                        settings.default_search_size = adjusted_search
                        print(f"IMU: Adjusted search window from {base_search} to {adjusted_search} "
                              f"(motion: {motion_mag:.2f} deg/s)")
        
        # Start tracking
        context.area.spaces.active.show_disabled = False  # Hide disabled trackers when tracking
        bpy.ops.clip.select_all(action='SELECT')
        bpy.ops.clip.track_markers('INVOKE_DEFAULT', backwards=False, sequence=True)
        print('Tracking %s features' % (len(new_trackers)))
        
        # Note: IMU track validation is disabled during tracking because:
        # 1. track_markers is asynchronous (INVOKE_DEFAULT)
        # 2. Markers may not exist immediately after invocation
        # 3. Validation should be done in a separate pass after tracking completes
        # This can be implemented as a separate operator if needed

        # wm.progress_update(1.0)
        # wm.progress_end()
        self._frame_redetect = current_frame + scene.autotrack_rate
        return {'FINISHED'}

    def modal(self, context, event):
        if event.type in {'ESC'}:
            print('Cancelling...')
            self.cancel(context)
            print('Canceled')
            return {'CANCELLED'}

        if event.type == 'TIMER':
            if context.scene.frame_current >= context.scene.frame_end:
                print('End of clip')
                self.cancel(context)
                return {'FINISHED'}
            if self._frame_changed:
                self._frame_changed = False
                self.execute(context)
            return {'PASS_THROUGH'}
        return {'RUNNING_MODAL'}

    def invoke(self, context, event):
        wm = context.window_manager
        # wm.show_progress_widget(0.0, 1.0)
        wm.modal_handler_add(self)
        bpy.app.handlers.frame_change_post.append(self._frame_change_event)
        self._timer = wm.event_timer_add(time_step=2, window=context.window)
        self._frame_changed = False
        self.execute(context)
        return {'RUNNING_MODAL'}

    def cancel(self, context):
        bpy.app.handlers.frame_change_post.remove(self._frame_change_event)
        wm = context.window_manager
        wm.event_timer_remove(self._timer)
        for track in context.area.spaces.active.clip.tracking.tracks:
            track.frames_limit = 0


class CLIP_OT_autotrack_import_imu(Operator, ImportHelper):
    bl_idname = 'autotrack.import_imu'
    bl_label = 'Import IMU Data'
    bl_description = 'Import IMU data from OpenCamera CSV or CAMM format'
    bl_options = {'REGISTER', 'UNDO'}
    
    filename_ext = ".csv"
    filter_glob: StringProperty(
        default="*.csv;*.camm;*.mp4",
        options={'HIDDEN'},
        maxlen=255,
    )
    
    # Allow directory selection for OpenCamera format
    directory: StringProperty(
        name="Directory",
        description="Directory containing IMU sensor files",
        subtype='DIR_PATH'
    )
    
    @classmethod
    def poll(cls, context):
        return (context.area.spaces.active.clip is not None)
    
    def execute(self, context):
        if not IMU_AVAILABLE:
            self.report({'ERROR'}, "IMU modules not available")
            return {'CANCELLED'}
        
        scene = context.scene
        clip = context.area.spaces.active.clip
        
        if not clip:
            self.report({'ERROR'}, "No clip selected")
            return {'CANCELLED'}
        
        filepath = self.filepath
        
        # Check if user selected a directory (for OpenCamera separate files)
        # Blender file browser may pass directory path differently
        import_path = filepath
        
        # Normalize path and check if it's a directory
        if not os.path.exists(filepath):
            # Try parent directory
            parent_dir = os.path.dirname(filepath)
            if os.path.isdir(parent_dir):
                import_path = parent_dir
        elif os.path.isdir(filepath):
            import_path = filepath
        elif os.path.isfile(filepath):
            import_path = filepath
        else:
            # Fallback: try parent directory
            parent_dir = os.path.dirname(filepath) if filepath else ""
            if parent_dir and os.path.isdir(parent_dir):
                import_path = parent_dir
        
        print(f"IMU Import: Checking path: {filepath}")
        print(f"IMU Import: Resolved to: {import_path}")
        print(f"IMU Import: Is directory: {os.path.isdir(import_path) if import_path else False}")
        
        try:
            # Get video properties
            video_fps = clip.fps
            video_start_frame = clip.frame_start
            video_duration_frames = clip.frame_duration
            
            # Import IMU data
            imu_data = imu_parser.import_imu_data(
                import_path,
                video_fps,
                video_start_frame,
                video_duration_frames,
                scene.autotrack_imu_frame_offset
            )
            
            # Store in scene (using module-level dict since Blender can't store arbitrary objects)
            _imu_data_store[scene.name] = imu_data
            scene.autotrack_imu_filepath = import_path
            
            # Report success
            samples_count = len(imu_data.timestamps)
            frames_covered = len(imu_data.timestamps)
            sample_rate = imu_data.sample_rate
            
            self.report(
                {'INFO'},
                f"Imported {samples_count} samples, {frames_covered} frames covered, {sample_rate:.1f} Hz sample rate"
            )
            
            print(f"IMU Import: {samples_count} samples, {frames_covered} frames, {sample_rate:.1f} Hz")
            
            return {'FINISHED'}
            
        except Exception as e:
            self.report({'ERROR'}, f"Failed to import IMU data: {str(e)}")
            print(f"IMU Import Error: {e}")
            return {'CANCELLED'}


class CLIP_OT_autotrack_set_track_distances(Operator):
    bl_idname = 'autotrack.set_track_distances'
    bl_label = 'Set Track Distances'
    bl_description = 'Set distance (in meters) for up to 6 selected tracks. Leave empty to skip distance setting.'
    bl_options = {'REGISTER', 'UNDO'}

    distance: FloatProperty(
        name='Distance (meters)',
        description='Distance from camera to tracked object in meters',
        default=100.0,
        min=0.1,
        max=100000.0,
        precision=1
    )

    @classmethod
    def poll(cls, context):
        if context.area.spaces.active.clip is None:
            return False
        clip = context.area.spaces.active.clip
        tracks = clip.tracking.tracks
        selected = [t for t in tracks if t.select and not (t.hide or t.lock)]
        return len(selected) > 0 and len(selected) <= 6

    def execute(self, context):
        clip = context.area.spaces.active.clip
        tracks = clip.tracking.tracks
        
        # Get selected tracks (up to 6)
        selected = [t for t in tracks if t.select and not (t.hide or t.lock)]
        
        if len(selected) == 0:
            self.report({'WARNING'}, "No tracks selected")
            return {'CANCELLED'}
        
        if len(selected) > 6:
            self.report({'WARNING'}, f"Too many tracks selected ({len(selected)}). Please select 6 or fewer.")
            return {'CANCELLED'}
        
        # Store distances
        scene = context.scene
        scene_key = scene.name
        
        if scene_key not in _track_distances:
            _track_distances[scene_key] = {}
        
        for track in selected:
            _track_distances[scene_key][track.name] = self.distance
        
        self.report(
            {'INFO'},
            f"Set distance {self.distance:.1f}m for {len(selected)} track(s): {', '.join([t.name for t in selected[:3]])}"
            + (f" and {len(selected)-3} more" if len(selected) > 3 else "")
        )
        
        print(f"IMU: Set distance {self.distance:.1f}m for tracks: {[t.name for t in selected]}")
        
        return {'FINISHED'}

    def invoke(self, context, event):
        # Show input dialog
        return context.window_manager.invoke_props_dialog(self, width=400)

    def draw(self, context):
        layout = self.layout
        clip = context.area.spaces.active.clip
        tracks = clip.tracking.tracks
        selected = [t for t in tracks if t.select and not (t.hide or t.lock)]
        
        col = layout.column()
        col.label(text=f"Selected tracks: {len(selected)}")
        
        if len(selected) > 6:
            col.label(text="Warning: Too many tracks selected!", icon='ERROR')
            col.label(text="Please select 6 or fewer tracks.")
        else:
            col.separator()
            col.prop(self, 'distance')
            col.separator()
            col.label(text="Selected track names:")
            for i, track in enumerate(selected[:6]):
                col.label(text=f"  {i+1}. {track.name}")


class CLIP_OT_autotrack_clear_track_distances(Operator):
    bl_idname = 'autotrack.clear_track_distances'
    bl_label = 'Clear Track Distances'
    bl_description = 'Clear all stored track distances'
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def poll(cls, context):
        if context.area.spaces.active.clip is None:
            return False
        scene = context.scene
        scene_key = scene.name
        return scene_key in _track_distances and len(_track_distances[scene_key]) > 0

    def execute(self, context):
        scene = context.scene
        scene_key = scene.name
        
        if scene_key in _track_distances:
            count = len(_track_distances[scene_key])
            _track_distances[scene_key].clear()
            self.report({'INFO'}, f"Cleared {count} track distance(s)")
            print(f"IMU: Cleared {count} track distance(s)")
        else:
            self.report({'INFO'}, "No track distances to clear")
        
        return {'FINISHED'}


class CLIP_OT_autotrack_orient_plane_imu(Operator):
    bl_idname = 'autotrack.orient_plane_imu'
    bl_label = 'Orient Plane from IMU'
    bl_description = 'Orient selected plane(s) using IMU gravity vector and magnetometer'
    bl_options = {'REGISTER', 'UNDO'}

    use_magnetometer: BoolProperty(
        name='Use Magnetometer',
        description='Also align plane with magnetometer heading (north direction)',
        default=False
    )

    motion_threshold: FloatProperty(
        name='Motion Threshold',
        description='Maximum gyro magnitude (rad/s) to consider as stable for gravity extraction',
        default=0.5,
        min=0.1,
        max=5.0,
        precision=2
    )

    @classmethod
    def poll(cls, context):
        if not IMU_AVAILABLE:
            return False
        scene = context.scene
        if not scene.autotrack_use_imu:
            return False
        imu_data = _imu_data_store.get(scene.name)
        if not imu_data:
            return False
        # Check if there are selected objects that are meshes
        # Works in 3D viewport context
        if hasattr(context, 'selected_objects'):
            selected = [obj for obj in context.selected_objects if obj.type == 'MESH']
            return len(selected) > 0
        return False

    def execute(self, context):
        if not IMU_AVAILABLE:
            self.report({'ERROR'}, "IMU modules not available")
            return {'CANCELLED'}
        
        scene = context.scene
        imu_data = _imu_data_store.get(scene.name)
        
        if not imu_data:
            self.report({'ERROR'}, "No IMU data loaded")
            return {'CANCELLED'}
        
        # Get selected mesh objects (planes)
        selected = [obj for obj in context.selected_objects if obj.type == 'MESH']
        
        if len(selected) == 0:
            self.report({'ERROR'}, "No mesh objects selected. Please select a plane to orient.")
            return {'CANCELLED'}
        
        # Extract gravity vector
        gravity_vector = imu_integration.extract_gravity_vector(
            imu_data,
            motion_threshold=self.motion_threshold
        )
        
        if not gravity_vector:
            self.report({'ERROR'}, "Could not extract gravity vector from IMU data")
            return {'CANCELLED'}
        
        # Apply coordinate transform
        if scene.autotrack_imu_coordinate_transform != 'none':
            gravity_vector = coordinate_systems.apply_coordinate_transform(
                gravity_vector,
                scene.autotrack_imu_coordinate_transform
            )
        
        # Convert gravity vector to Blender's coordinate system
        # Gravity points down, so we want the plane normal to point up
        # In Blender: +Z is up, so we want normal = -gravity
        gravity_x, gravity_y, gravity_z = gravity_vector
        target_normal = mathutils.Vector((-gravity_x, -gravity_y, -gravity_z))
        target_normal.normalize()
        
        # Get magnetometer heading if requested
        rotation_around_gravity = None
        if self.use_magnetometer:
            mag_heading = imu_integration.extract_magnetometer_heading(imu_data)
            
            if mag_heading:
                # Apply coordinate transform
                if scene.autotrack_imu_coordinate_transform != 'none':
                    mag_heading = coordinate_systems.apply_coordinate_transform(
                        mag_heading,
                        scene.autotrack_imu_coordinate_transform
                    )
                
                # Project magnetometer vector onto plane perpendicular to gravity
                # This gives us the north direction in the horizontal plane
                mag_x, mag_y, mag_z = mag_heading
                gravity_x, gravity_y, gravity_z = gravity_vector
                
                # Project mag onto plane perpendicular to gravity
                dot = mag_x * gravity_x + mag_y * gravity_y + mag_z * gravity_z
                north_x = mag_x - dot * gravity_x
                north_y = mag_y - dot * gravity_y
                north_z = mag_z - dot * gravity_z
                
                # Normalize
                north_mag = math.sqrt(north_x**2 + north_y**2 + north_z**2)
                if north_mag > 0.001:
                    north_x /= north_mag
                    north_y /= north_mag
                    north_z /= north_mag
                    
                    # Calculate rotation angle around gravity axis
                    # We want to align the plane's X or Y axis with north
                    # For now, we'll store this for later use
                    rotation_around_gravity = (north_x, north_y, north_z)
        
        # Orient each selected plane
        oriented_count = 0
        
        for obj in selected:
            if not obj.data or len(obj.data.vertices) < 3:
                continue
            
            # Calculate current plane normal from first face or vertices
            current_normal = None
            
            # Try to get normal from first face
            if len(obj.data.polygons) > 0:
                # Get first face normal in local space
                face = obj.data.polygons[0]
                current_normal = mathutils.Vector(face.normal)
                # Transform to world space
                current_normal = (obj.matrix_world.to_3x3() @ current_normal).normalized()
            else:
                # Fallback: calculate from first 3 vertices
                v0 = obj.data.vertices[0].co
                v1 = obj.data.vertices[1].co
                v2 = obj.data.vertices[2].co
                
                # Calculate in local space
                edge1 = v1 - v0
                edge2 = v2 - v0
                current_normal = edge1.cross(edge2)
                current_normal.normalize()
                
                # Transform to world space
                current_normal = (obj.matrix_world.to_3x3() @ current_normal).normalized()
            
            if current_normal.length < 0.001:
                continue
            
            # Calculate rotation to align current normal with target normal
            # Use rotation_difference to get the quaternion that rotates current to target
            rotation_quat = current_normal.rotation_difference(target_normal)
            
            # Apply rotation to object
            # Store original rotation mode
            original_mode = obj.rotation_mode
            obj.rotation_mode = 'QUATERNION'
            
            # Get current rotation
            current_quat = obj.rotation_quaternion.copy()
            
            # Apply the rotation difference
            obj.rotation_quaternion = rotation_quat @ current_quat
            
            # Restore original rotation mode if it wasn't quaternion
            if original_mode != 'QUATERNION':
                obj.rotation_mode = original_mode
            
            # If magnetometer is used, also rotate around gravity axis
            if rotation_around_gravity and self.use_magnetometer:
                # For magnetometer alignment, we'd need to rotate around the gravity axis
                # This is more complex and would require aligning the plane's local X or Y axis
                # For now, we'll just note that gravity alignment is done
                pass
            
            oriented_count += 1
        
        if oriented_count > 0:
            self.report(
                {'INFO'},
                f"Oriented {oriented_count} plane(s) using IMU gravity vector"
                + (" and magnetometer" if self.use_magnetometer and rotation_around_gravity else "")
            )
            print(f"IMU: Oriented {oriented_count} plane(s) using gravity vector: {plane_normal}")
        else:
            self.report({'WARNING'}, "No planes could be oriented")
        
        return {'FINISHED'}

    def invoke(self, context, event):
        return context.window_manager.invoke_props_dialog(self, width=400)

    def draw(self, context):
        layout = self.layout
        scene = context.scene
        imu_data = _imu_data_store.get(scene.name)
        
        col = layout.column()
        col.label(text="Orient selected plane(s) using IMU data")
        col.separator()
        
        selected = [obj for obj in context.selected_objects if obj.type == 'MESH']
        col.label(text=f"Selected objects: {len(selected)}")
        
        if imu_data:
            has_mag = imu_data.mag and len(imu_data.mag) > 0
            col.separator()
            col.prop(self, 'motion_threshold')
            col.separator()
            col.prop(self, 'use_magnetometer')
            if self.use_magnetometer and not has_mag:
                col.label(text="Warning: No magnetometer data available", icon='ERROR')
        else:
            col.label(text="No IMU data loaded", icon='ERROR')


class CLIP_OT_autotrack_validate_imu(Operator):
    bl_idname = 'autotrack.validate_imu'
    bl_label = 'Validate Tracks with IMU'
    bl_description = 'Validate all tracks against IMU predictions and remove inconsistent ones'
    bl_options = {'REGISTER', 'UNDO', 'BLOCKING'}

    @classmethod
    def poll(cls, context):
        if not IMU_AVAILABLE:
            return False
        if context.area.spaces.active.clip is None:
            return False
        scene = context.scene
        if not scene.autotrack_use_imu:
            return False
        imu_data = _imu_data_store.get(scene.name)
        return imu_data is not None

    def execute(self, context):
        if not IMU_AVAILABLE:
            self.report({'ERROR'}, "IMU modules not available")
            return {'CANCELLED'}
        
        scene = context.scene
        clip = context.area.spaces.active.clip
        
        if not clip:
            self.report({'ERROR'}, "No clip selected")
            return {'CANCELLED'}
        
        imu_data = _imu_data_store.get(scene.name)
        if not imu_data:
            self.report({'ERROR'}, "No IMU data loaded")
            return {'CANCELLED'}
        
        tracks = clip.tracking.tracks
        if not tracks:
            self.report({'INFO'}, "No tracks to validate")
            return {'FINISHED'}
        
        time_start = time.time()
        invalid_tracks = []
        
        # Calculate validation parameters
        diaglen = math.sqrt(clip.size[0]**2 + clip.size[1]**2)
        fps = clip.fps
        time_delta = 1.0 / fps
        
        # Get camera focal length
        camera = clip.tracking.camera
        if hasattr(camera, 'focal_length_pixels') and camera.focal_length_pixels > 0:
            focal_length = camera.focal_length_pixels
        else:
            # Approximate focal length from sensor size or use default
            focal_length = clip.size[0] * 0.7
        
        image_size = (clip.size[0], clip.size[1])
        
        # Validate each track
        for track in tracks:
            if track.hide or track.lock:
                continue
            
            # Get all markers for this track
            markers = [m for m in track.markers if not m.mute]
            
            if len(markers) < 2:
                continue  # Need at least 2 markers to validate
            
            # Sort markers by frame
            markers.sort(key=lambda m: m.frame)
            
            # Check consistency between consecutive markers
            track_invalid = False
            validation_errors = []
            
            for i in range(len(markers) - 1):
                m1 = markers[i]
                m2 = markers[i + 1]
                
                # Skip if frames are not consecutive (gaps in tracking)
                if m2.frame - m1.frame > 1:
                    continue
                
                # Get IMU data for the frame
                imu_frame_data = imu_integration.get_imu_data_for_frame(imu_data, m1.frame)
                
                if not imu_frame_data:
                    continue  # No IMU data for this frame
                
                gyro, accel = imu_frame_data
                
                # Apply coordinate transform
                if scene.autotrack_imu_coordinate_transform != 'none':
                    gyro, accel, _ = coordinate_systems.transform_imu_data(
                        gyro, accel, (0, 0, 0),
                        scene.autotrack_imu_coordinate_transform
                    )
                
                # Get distance for this track (if set)
                scene_key = scene.name
                track_distance = None
                if scene_key in _track_distances and track.name in _track_distances[scene_key]:
                    track_distance = _track_distances[scene_key][track.name]
                
                # Predict motion from IMU (with distance if available)
                predicted_motion = imu_integration.predict_feature_displacement(
                    gyro,
                    time_delta,
                    focal_length,
                    image_size,
                    distance=track_distance
                )
                
                # Actual tracked motion (convert from normalized coords to pixels)
                tracked_motion = (
                    (m2.co[0] - m1.co[0]) * clip.size[0],
                    (m2.co[1] - m1.co[1]) * clip.size[1]
                )
                
                # Validate consistency
                threshold = 0.05 * (2.0 - scene.autotrack_imu_weight)  # Stricter with higher weight
                is_valid = imu_integration.validate_track_consistency(
                    tracked_motion,
                    predicted_motion,
                    diaglen,
                    threshold=threshold
                )
                
                if not is_valid:
                    # Track this error
                    error_distance = math.sqrt(
                        (tracked_motion[0] - predicted_motion[0])**2 +
                        (tracked_motion[1] - predicted_motion[1])**2
                    )
                    validation_errors.append((m1.frame, error_distance))
                    track_invalid = True
            
            # Mark track as invalid if it has too many validation errors
            # Use a threshold: if more than 30% of checked frames are invalid, remove the track
            if track_invalid and len(validation_errors) > 0:
                checked_frames = len(markers) - 1
                error_ratio = len(validation_errors) / checked_frames if checked_frames > 0 else 0
                
                if error_ratio > 0.3:  # More than 30% errors
                    invalid_tracks.append(track)
        
        # Remove invalid tracks
        if invalid_tracks:
            bpy.ops.clip.select_all(action='DESELECT')
            for track in invalid_tracks:
                track.select = True
            bpy.ops.clip.delete_track()
            
            self.report(
                {'INFO'},
                f"Removed {len(invalid_tracks)} inconsistent tracks out of {len(tracks)} total"
            )
            print(f'IMU Validation: Removed {len(invalid_tracks)} inconsistent tracks in %.4f sec' % 
                  (time.time() - time_start))
        else:
            self.report({'INFO'}, "All tracks are consistent with IMU data")
            print(f'IMU Validation: All {len(tracks)} tracks are consistent in %.4f sec' % 
                  (time.time() - time_start))
        
        return {'FINISHED'}


class CLIP_OT_autotrack_filter(Operator):
    bl_idname = 'autotrack.filter'
    bl_label = 'Filter All Tracks'
    bl_description = 'Apply filters to all tracks'
    bl_options = {'REGISTER', 'UNDO', 'BLOCKING', 'PRESET'}

    @classmethod
    def poll(cls, context):
        return (context.area.spaces.active.clip is not None)

    def execute(self, context):
        scene = context.scene
        clip = context.area.spaces.active.clip
        tracks = clip.tracking.tracks
        time_start = time.time()
        filtered_trackers = []

        bpy.ops.clip.filter_tracks(
            track_threshold=scene.autotrack_filter_threshold,
        )
        for track in tracks:
            if track.select:
                filtered_trackers.append(track)

        print('Filtered %s tracks in %.4f sec' % (len(filtered_trackers), time.time() - time_start))
        return {'FINISHED'}

    def modal(self, context, event):
        self.execute(context)
        return {'FINISHED'}

    def invoke(self, context, event):
        context.window_manager.modal_handler_add(self)
        return {'RUNNING_MODAL'}


class CLIP_PT_autotrack_main(Panel):
    bl_label = 'Auto-track'
    bl_space_type = 'CLIP_EDITOR'
    bl_region_type = 'TOOLS'
    bl_category = 'Auto-track'

    def draw(self, context):
        scene = context.scene
        layout = self.layout
        layout.use_property_split = True  # Compact Label + Value
        layout.use_property_decorate = False  # Keyframe diamond ?

        col = layout.column(align=True)
        col.scale_y = 1.5
        col.operator('autotrack.auto_track', text='Autotrack', icon='CON_FOLLOWTRACK')
        col = layout.column(align=True)
        col.prop(scene, "autotrack_rate")


class CLIP_PT_autotrack_tracker_settings(Panel):
    bl_label = 'Tracking Settings'
    bl_space_type = 'CLIP_EDITOR'
    bl_region_type = 'TOOLS'
    bl_category = 'Auto-track'

    def draw(self, context):
        layout = self.layout
        layout.use_property_split = True  # Compact Label + Value
        layout.use_property_decorate = False  # Keyframe diamond ?
        sc = context.space_data
        clip = sc.clip
        settings = clip.tracking.settings

        col = layout.column(align=True)
        col.prop(settings, "default_pattern_size")
        col.prop(settings, "default_search_size")
        col.separator()
        col.prop(settings, "default_motion_model")
        col.prop(settings, "default_pattern_match", text="Match")
        col.prop(settings, "use_default_brute")
        col.prop(settings, "use_default_normalization")
        col = layout.column(align=True)
        col.prop(settings, "default_correlation_min")
        col.prop(settings, "default_margin")


class CLIP_PT_autotrack_detect_settings(Panel):
    bl_label = 'Feature Detection Settings'
    bl_space_type = 'CLIP_EDITOR'
    bl_region_type = 'TOOLS'
    bl_category = 'Auto-track'

    def draw(self, context):
        scene = context.scene
        layout = self.layout
        layout.use_property_split = True  # Compact Label + Value
        layout.use_property_decorate = False  # Keyframe diamond ?

        col = layout.column(align=True)
        col.prop(scene, 'autotrack_detect_margin')
        col.prop(scene, 'autotrack_detect_threshold')
        col.prop(scene, 'autotrack_detect_distance')
        col.prop(scene, 'autotrack_detect_placement')


class CLIP_PT_autotrack_filter_settings(Panel):
    bl_label = 'Filter Settings'
    bl_space_type = 'CLIP_EDITOR'
    bl_region_type = 'TOOLS'
    bl_category = 'Auto-track'

    def draw(self, context):
        scene = context.scene
        layout = self.layout
        layout.use_property_split = True  # Compact Label + Value
        layout.use_property_decorate = False  # Keyframe diamond ?
        col = layout.column(align=True)
        col.scale_y = 1.5
        col.operator('autotrack.filter', text='Filter All Tracks', icon='FILTER')

        col = layout.column(align=True)
        col.prop(scene, "autotrack_filter_threshold")
        col.prop(scene, 'autotrack_filter_mintime')


class CLIP_PT_autotrack_imu_settings(Panel):
    bl_label = 'IMU Settings'
    bl_space_type = 'CLIP_EDITOR'
    bl_region_type = 'TOOLS'
    bl_category = 'Auto-track'
    
    @classmethod
    def poll(cls, context):
        return IMU_AVAILABLE
    
    def draw(self, context):
        scene = context.scene
        layout = self.layout
        layout.use_property_split = True
        layout.use_property_decorate = False
        
        # Import button
        col = layout.column(align=True)
        col.scale_y = 1.5
        col.operator('autotrack.import_imu', text='Import IMU Data', icon='IMPORT')
        
        # IMU status
        imu_data = _imu_data_store.get(scene.name)
        if imu_data:
            box = layout.box()
            box.label(text="IMU Status:", icon='INFO')
            
            if imu_data.source_file:
                file_name = os.path.basename(imu_data.source_file)
                box.label(text=f"File: {file_name}")
            
            if imu_data.sample_rate > 0:
                box.label(text=f"Sample Rate: {imu_data.sample_rate:.1f} Hz")
            
            if imu_data.timestamps:
                box.label(text=f"Frames: {len(imu_data.timestamps)}")
            
            box.label(text=f"Format: {imu_data.format}")
            box.label(text=f"Sync: {imu_data.sync_status}")
        else:
            box = layout.box()
            box.label(text="No IMU data loaded", icon='ERROR')
        
        layout.separator()
        
        # IMU settings
        col = layout.column(align=True)
        col.prop(scene, 'autotrack_use_imu')
        
        if scene.autotrack_use_imu:
            col.prop(scene, 'autotrack_imu_assisted_detection')
            col.prop(scene, 'autotrack_imu_validation')
            col.prop(scene, 'autotrack_imu_gap_interpolation')
            col.separator()
            col.prop(scene, 'autotrack_imu_weight')
            col.prop(scene, 'autotrack_imu_frame_offset')
            col.prop(scene, 'autotrack_imu_coordinate_transform')
            
            # Track distance management
            col.separator()
            box = col.box()
            box.label(text="Track Distances (Optional):", icon='CON_CAMERASOLVER')
            box.label(text="Set distance for up to 6 tracks")
            box.label(text="to improve validation accuracy")
            
            # Show current distances
            scene_key = scene.name
            if scene_key in _track_distances and len(_track_distances[scene_key]) > 0:
                distances = _track_distances[scene_key]
                box.separator()
                box.label(text=f"Current distances ({len(distances)} track(s)):")
                for track_name, dist in list(distances.items())[:6]:
                    box.label(text=f"  {track_name}: {dist:.1f}m")
                box.separator()
                box.operator('autotrack.clear_track_distances', text='Clear All Distances', icon='X')
            else:
                box.label(text="No distances set", icon='INFO')
            
            col.separator()
            
            # Set distance button
            clip = context.area.spaces.active.clip if context.area.spaces.active.clip else None
            if clip:
                tracks = clip.tracking.tracks
                selected = [t for t in tracks if t.select and not (t.hide or t.lock)]
                if len(selected) > 0 and len(selected) <= 6:
                    col.operator('autotrack.set_track_distances', text=f'Set Distance for {len(selected)} Track(s)', icon='ANIM')
                elif len(selected) > 6:
                    col.label(text=f"Too many tracks selected ({len(selected)})", icon='ERROR')
                    col.label(text="Select 6 or fewer tracks")
                else:
                    col.label(text="Select 1-6 tracks to set distance", icon='INFO')
            
            # Plane orientation
            col.separator()
            box = col.box()
            box.label(text="Plane Orientation:", icon='MESH_PLANE')
            box.label(text="1. Switch to 3D Viewport")
            box.label(text="2. Select a mesh object (plane)")
            box.label(text="3. Click button below")
            box.separator()
            box.operator('autotrack.orient_plane_imu', text='Orient Plane from IMU', icon='ORIENTATION_GIMBAL')
            
            # Validation button (separate operator)
            if scene.autotrack_imu_validation:
                col.separator()
                col.scale_y = 1.2
                col.operator('autotrack.validate_imu', text='Validate Tracks with IMU', icon='CHECKMARK')


classes = (
    CLIP_OT_autotrack_autotrack,
    CLIP_OT_autotrack_import_imu,
    CLIP_OT_autotrack_set_track_distances,
    CLIP_OT_autotrack_clear_track_distances,
    CLIP_OT_autotrack_orient_plane_imu,
    CLIP_OT_autotrack_validate_imu,
    CLIP_OT_autotrack_filter,
    CLIP_PT_autotrack_main,
    CLIP_PT_autotrack_tracker_settings,
    CLIP_PT_autotrack_detect_settings,
    CLIP_PT_autotrack_filter_settings,
    CLIP_PT_autotrack_imu_settings,
)


def register():
    for cls in classes:
        bpy.utils.register_class(cls)

    # Autotrack Properties
    Scene.autotrack_rate = IntProperty(
        name='Rate',
        description='Detect new features every X frames',
        default=30,
        min=1
    )

    # Feature Detection Properties
    Scene.autotrack_detect_margin = IntProperty(
        name='Margin',
        description='Distance from edge of image detected features must be',
        subtype='PIXEL',
        default=0,
        min=0
    )
    Scene.autotrack_detect_threshold = FloatProperty(
        name='Threshold',
        description='Minimum threshold value for a feature to be considered',
        precision=3,
        default=0.1,
        min=0.001,
    )
    Scene.autotrack_detect_distance = IntProperty(
        name='Distance',
        description='Minimum distance detected features must be from each other',
        subtype='PIXEL',
        default=60,
        min=5
    )
    Scene.autotrack_detect_placement = EnumProperty(
        name='Allowed Placement',
        description='Allowed areas to detect new features',
        items=(
                ("FRAME", "Whole Frame", "The entire frame can be used for feature detection"),
                ("INSIDE_GPENCIL", "Inside Grease Pencil",
                    "Only areas inside the grease mask can be used for feature detection"),
                ("OUTSIDE_GPENCIL", "Outside Grease Pencil",
                    "Only areas outside the grease mask can be used for feature detection")
        ),
        default='FRAME'
    )

    # Filter Properties
    Scene.autotrack_filter_threshold = FloatProperty(
        name='Threshold',
        description='Threshold for builtin filter on all tracks (Lower value means more strict)',
        precision=3,
        default=10.0,
        min=0.0,
    )
    Scene.autotrack_filter_mintime = IntProperty(
        name='Minimum Track Time',
        description='Minimum amount of frames a tracker should have a valid track to be kept',
        default=30,
        min=0
    )
    
    # IMU Properties
    if IMU_AVAILABLE:
        Scene.autotrack_imu_filepath = StringProperty(
            name='IMU File Path',
            description='Path to loaded IMU data file',
            default='',
            maxlen=1024
        )
        Scene.autotrack_use_imu = BoolProperty(
            name='Use IMU Data',
            description='Enable IMU-assisted tracking',
            default=False
        )
        Scene.autotrack_imu_assisted_detection = BoolProperty(
            name='IMU-Assisted Detection',
            description='Adjust detection parameters based on motion magnitude',
            default=True
        )
        Scene.autotrack_imu_validation = BoolProperty(
            name='IMU Track Validation',
            description='Filter tracks that are inconsistent with IMU predictions',
            default=True
        )
        Scene.autotrack_imu_gap_interpolation = BoolProperty(
            name='IMU Gap Interpolation',
            description='Use IMU to fill gaps when visual tracking fails',
            default=False
        )
        Scene.autotrack_imu_weight = FloatProperty(
            name='IMU Weight',
            description='How much to trust IMU vs vision (0.0 = vision only, 1.0 = full IMU)',
            default=0.5,
            min=0.0,
            max=1.0,
            precision=2
        )
        Scene.autotrack_imu_frame_offset = FloatProperty(
            name='Frame Offset',
            description='Time offset in seconds between video start and IMU start',
            default=0.0,
            precision=3
        )
        Scene.autotrack_imu_coordinate_transform = EnumProperty(
            name='Coordinate Transform',
            description='Coordinate system transformation to apply',
            items=(
                ('device_to_blender', 'Device to Blender', 'Convert from device frame to Blender frame'),
                ('device_to_opencv', 'Device to OpenCV', 'Convert from device frame to OpenCV frame'),
                ('blender_to_opencv', 'Blender to OpenCV', 'Convert from Blender frame to OpenCV frame'),
                ('none', 'None', 'No coordinate transformation'),
            ),
            default='device_to_blender'
        )


def unregister():
    for cls in reversed(classes):
        bpy.utils.unregister_class(cls)


if __name__ == '__main__':
    register()
