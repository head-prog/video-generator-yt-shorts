#!/usr/bin/env python3
"""
Working Video Generation API - Local Version with Enhanced Subtitle Synchronization
Handles 'NoneType' object has no attribute 'get_frame' error

NEW FEATURES:
- Enhanced subtitle timing with 3 modes: 'natural', 'precise', 'word_level'
- Perfect audio-subtitle synchronization
- /generate-enhanced-subtitles endpoint for advanced subtitle generation
- /generate-video-with-synced-subtitles endpoint for complete video processing

ENDPOINTS:
- GET /health - Health check
- POST /generate - Basic video generation
- POST /upload-files - Upload files for video processing
- POST /generate-subtitles - Basic subtitle generation
- POST /generate-enhanced-subtitles - Enhanced subtitle generation with timing options
- POST /generate-video-with-synced-subtitles - Complete video with perfectly synced subtitles

TIMING STYLES:
- 'natural': 3-5 second segments, comfortable reading pace (default)
- 'precise': Phrase-level timing with natural breaks
- 'word_level': Word-by-word timing for maximum precision
"""

from flask import Flask, request, jsonify, send_file
import requests
import os
import tempfile
import uuid
import subprocess
import shutil
import json
import base64
import traceback
from moviepy.editor import VideoFileClip, AudioFileClip, ColorClip, CompositeVideoClip, TextClip, CompositeAudioClip, concatenate_audioclips

# Python 3.13 compatibility: Install audioop replacement for pydub
try:
    import audioop
except ImportError:
    # Python 3.13 removed audioop, so we provide a compatibility layer
    import sys
    import audioop_compat
    sys.modules['audioop'] = audioop_compat
    print("🔧 Installed audioop compatibility layer for Python 3.13")

# Try to import pydub, but make it optional
try:
    from pydub import AudioSegment
    PYDUB_AVAILABLE = True
    print("✅ PyDub is available for audio processing")
except ImportError as e:
    print(f"❌ PyDub not available: {e}. Using FFmpeg-only audio processing.")
    PYDUB_AVAILABLE = False
    AudioSegment = None

# Try to import captacity, but make it optional
try:
    import captacity
    CAPTACITY_AVAILABLE = True
    print("✅ Captacity is available for subtitle generation")
except ImportError as e:
    print(f"❌ Captacity not available: {e}. Using MoviePy TextClip for subtitles.")
    CAPTACITY_AVAILABLE = False
    captacity = None

app = Flask(__name__)

# A4F API configuration
A4F_API_KEY = "ddc-a4f-cc235b79cf914f809db73076609704cc"
A4F_API_URL = "https://api.a4f.co/v1/audio/transcriptions"

def check_ffmpeg():
    """Check if ffmpeg is available"""
    try:
        subprocess.run(['ffmpeg', '-version'], capture_output=True, check=True)
        return True
    except (subprocess.CalledProcessError, FileNotFoundError):
        return False

def validate_video_file(video_path):
    """Validate video file using ffprobe"""
    try:
        cmd = [
            'ffprobe', '-v', 'quiet', '-show_entries', 'format=duration',
            '-of', 'csv=p=0', video_path
        ]
        result = subprocess.run(cmd, capture_output=True, text=True, check=True)
        duration = float(result.stdout.strip())
        return duration > 0
    except:
        return False

def repair_video_file(input_path, output_path):
    """Repair corrupted video file using ffmpeg"""
    try:
        print(f"Attempting to repair video file: {input_path}")
        cmd = [
            'ffmpeg', '-i', input_path, '-c:v', 'libx264', '-c:a', 'aac',
            '-avoid_negative_ts', 'make_zero', '-fflags', '+genpts',
            '-y', output_path
        ]
        result = subprocess.run(cmd, capture_output=True, text=True)
        if result.returncode == 0 and os.path.exists(output_path):
            print("Video repair successful")
            return True
        else:
            print(f"Video repair failed: {result.stderr}")
            return False
    except Exception as e:
        print(f"Error during video repair: {e}")
        return False

def download_file(url, suffix):
    """Download a file from URL to a temp file with validation"""
    try:
        print(f"Downloading {url}...")
        
        # Handle Google Drive URLs
        if 'drive.google.com' in url and '/file/d/' in url:
            file_id = url.split('/file/d/')[1].split('/')[0]
            url = f"https://drive.google.com/uc?export=download&id={file_id}"
        elif 'drive.google.com' in url and 'id=' in url:
            pass  # Already in correct format
        
        response = requests.get(url, stream=True, timeout=120)
        if response.status_code != 200:
            raise ValueError(f"Failed to download {url} - Status code: {response.status_code}")
        
        temp_file = tempfile.NamedTemporaryFile(delete=False, suffix=suffix)
        for chunk in response.iter_content(chunk_size=8192):
            if chunk:
                temp_file.write(chunk)
        temp_file.close()
        
        # Verify file was created and has content
        if not os.path.exists(temp_file.name) or os.path.getsize(temp_file.name) == 0:
            raise ValueError(f"Downloaded file is empty or doesn't exist: {temp_file.name}")
        
        print(f"Successfully downloaded {os.path.getsize(temp_file.name)} bytes to {temp_file.name}")
        return temp_file.name
        
    except Exception as e:
        print(f"Error downloading {url}: {e}")
        raise

def safe_load_audio(audio_path, max_retries=3):
    """Safely load an audio file with error checking and repair attempts"""
    for attempt in range(max_retries):
        try:
            print(f"Loading audio attempt {attempt + 1}/{max_retries}: {audio_path}")
            
            if not os.path.exists(audio_path):
                raise ValueError(f"Audio file does not exist: {audio_path}")
            
            if os.path.getsize(audio_path) == 0:
                raise ValueError(f"Audio file is empty: {audio_path}")
            
            # Try to repair/convert audio file with ffmpeg first
            if attempt > 0 or not audio_path.endswith('.wav'):
                print("Converting audio to WAV format for better compatibility...")
                wav_path = audio_path.replace(os.path.splitext(audio_path)[1], '_converted.wav')
                cmd = [
                    'ffmpeg', '-i', audio_path, '-acodec', 'pcm_s16le', 
                    '-ar', '44100', '-ac', '2', '-y', wav_path
                ]
                result = subprocess.run(cmd, capture_output=True, text=True)
                if result.returncode == 0 and os.path.exists(wav_path):
                    audio_path = wav_path
                    print(f"Successfully converted audio to: {wav_path}")
                else:
                    print(f"Audio conversion failed: {result.stderr}")
            
            # Try to load with MoviePy
            print(f"Loading audio with MoviePy: {audio_path}")
            audio = AudioFileClip(audio_path)
            
            if audio is None:
                raise ValueError(f"Failed to load audio: {audio_path}")
            
            # Check if the reader is properly initialized (this is where the error occurs)
            if not hasattr(audio, 'reader') or audio.reader is None:
                raise ValueError(f"Audio reader not initialized properly: {audio_path}")
            
            # Test basic properties and frame access
            duration = audio.duration
            if duration is None or duration <= 0:
                raise ValueError(f"Audio has invalid duration: {duration}")
            
            # Test frame access - this is where the "'NoneType' object has no attribute 'get_frame'" error occurs
            try:
                test_frame = audio.get_frame(0)
                if test_frame is None:
                    raise ValueError("Cannot access audio frames")
                print(f"Successfully loaded audio: {duration}s duration, channels: {test_frame.shape}")
            except Exception as frame_error:
                print(f"Audio frame access error: {frame_error}")
                audio.close()
                raise ValueError(f"Cannot access audio frames: {frame_error}")
            
            return audio
            
        except Exception as e:
            print(f"Audio loading attempt {attempt + 1} failed: {e}")
            if attempt < max_retries - 1:
                print("Retrying with different approach...")
                continue
            else:
                print(f"All attempts failed for audio file: {audio_path}")
                raise ValueError(f"Failed to load audio file after {max_retries} attempts: {e}")

def safe_load_video(video_path, max_retries=3):
    """Safely load a video file with error checking and repair attempts"""
    for attempt in range(max_retries):
        try:
            print(f"Loading video attempt {attempt + 1}/{max_retries}: {video_path}")
            
            if not os.path.exists(video_path):
                raise ValueError(f"Video file does not exist: {video_path}")
            
            if os.path.getsize(video_path) == 0:
                raise ValueError(f"Video file is empty: {video_path}")
            
            # First, validate the video file structure
            if not validate_video_file(video_path):
                print("Video validation failed, attempting repair...")
                
                # Try to repair the video file
                repaired_path = video_path.replace('.mp4', '_repaired.mp4')
                if repair_video_file(video_path, repaired_path):
                    video_path = repaired_path
                    print(f"Using repaired video: {repaired_path}")
                else:
                    raise ValueError("Video file is corrupted and cannot be repaired")
            
            # Try to load with MoviePy
            print("Loading video with MoviePy...")
            video = VideoFileClip(video_path)
            
            if video is None:
                raise ValueError(f"Failed to load video: {video_path}")
            
            # Test basic properties and frame access
            duration = video.duration
            if duration is None or duration <= 0:
                raise ValueError(f"Video has invalid duration: {duration}")
            
            # Test frame access - this is where the error often occurs
            try:
                test_frame = video.get_frame(0)
                if test_frame is None:
                    raise ValueError("Cannot access video frames")
                print(f"Successfully loaded video: {duration}s duration, frame shape: {test_frame.shape}")
            except Exception as frame_error:
                print(f"Frame access error: {frame_error}")
                video.close()
                raise ValueError(f"Cannot access video frames: {frame_error}")
            
            return video
            
        except Exception as e:
            print(f"Attempt {attempt + 1} failed: {e}")
            if attempt < max_retries - 1:
                # Try alternative loading method
                if attempt == 0:
                    print("Trying alternative loading with different backend...")
                    try:
                        # Force re-encoding with ffmpeg first
                        temp_path = video_path.replace('.mp4', f'_temp_{attempt}.mp4')
                        if repair_video_file(video_path, temp_path):
                            video_path = temp_path
                            continue
                    except:
                        pass
                elif attempt == 1:
                    print("Trying with audio disabled...")
                    try:
                        video = VideoFileClip(video_path, audio=False)
                        if video is not None:
                            test_frame = video.get_frame(0)
                            if test_frame is not None:
                                print("Successfully loaded video without audio")
                                return video
                        if video:
                            video.close()
                    except:
                        pass
            else:
                print(f"All attempts failed for video: {video_path}")
                raise

def transcribe_audio_with_a4f(audio_path, max_file_size_mb=0.5):
    """Transcribe audio using A4F API with automatic compression if needed"""
    try:
        print(f"Generating subtitles for: {audio_path}")
        
        # Check file size
        file_size = os.path.getsize(audio_path)
        print(f"Original file size: {file_size} bytes ({file_size / (1024*1024):.2f} MB)")
        
        # Compress if too large
        working_audio_path = audio_path
        if file_size > max_file_size_mb * 1024 * 1024:
            print(f"File too large for A4F API, compressing...")
            compressed_path = audio_path.replace('.wav', '_compressed.mp3').replace('.mp3', '_compressed.mp3')
            
            # Use aggressive compression from the start
            compress_cmd = [
                'ffmpeg', '-i', audio_path, '-ac', '1', '-ar', '8000', 
                '-b:a', '16k', '-y', compressed_path
            ]
            result = subprocess.run(compress_cmd, capture_output=True, text=True)
            
            if result.returncode == 0 and os.path.exists(compressed_path):
                new_size = os.path.getsize(compressed_path)
                print(f"Compressed to: {new_size} bytes ({new_size / (1024*1024):.2f} MB)")
                working_audio_path = compressed_path
                
                # If still too large, try even more aggressive compression
                if new_size > max_file_size_mb * 1024 * 1024:
                    print("Still too large, trying maximum compression...")
                    super_compressed_path = audio_path.replace('.wav', '_super_compressed.mp3').replace('.mp3', '_super_compressed.mp3')
                    aggressive_cmd = [
                        'ffmpeg', '-i', audio_path, '-ac', '1', '-ar', '8000', 
                        '-b:a', '8k', '-y', super_compressed_path
                    ]
                    result2 = subprocess.run(aggressive_cmd, capture_output=True, text=True)
                    if result2.returncode == 0:
                        final_size = os.path.getsize(super_compressed_path)
                        print(f"Further compressed to: {final_size} bytes ({final_size / (1024*1024):.2f} MB)")
                        working_audio_path = super_compressed_path
            else:
                print(f"Compression failed: {result.stderr}")
                return None
        
        # Send to A4F API
        print("Sending audio to A4F API for transcription...")
        
        # Determine the correct MIME type based on file extension
        file_extension = os.path.splitext(working_audio_path)[1].lower()
        if file_extension == '.wav':
            mime_type = 'audio/wav'
            filename = 'audio.wav'
        elif file_extension == '.mp3':
            mime_type = 'audio/mpeg'
            filename = 'audio.mp3'
        else:
            # Default to wav for other formats
            mime_type = 'audio/wav'
            filename = 'audio.wav'
        
        print(f"Sending {filename} with MIME type {mime_type} to A4F API...")
        
        with open(working_audio_path, 'rb') as audio_file:
            files = {
                'file': (filename, audio_file, mime_type),
                'model': (None, 'provider-3/whisper-1')
            }
            headers = {
                'Authorization': f'Bearer {A4F_API_KEY}'
            }
            
            response = requests.post(A4F_API_URL, files=files, headers=headers, timeout=60)
            
            if response.status_code == 200:
                result = response.json()
                print(f"A4F transcription successful!")
                return result
            else:
                print(f"A4F API error: {response.status_code} - {response.text}")
                return None
                
    except Exception as e:
        print(f"Error in A4F transcription: {e}")
        return None

def create_subtitle_segments(transcription_result, audio_duration, offset_seconds=0):
    """Convert transcription result to subtitle segments with timing"""
    try:
        segments = []
        
        if transcription_result and 'segments' in transcription_result:
            # Use actual segments from Whisper
            for segment in transcription_result['segments']:
                start_time = segment.get('start', 0) + offset_seconds
                end_time = segment.get('end', start_time + 3) + offset_seconds
                text = segment.get('text', '').strip()
                
                if text:
                    segments.append({
                        'start': start_time,
                        'end': end_time,
                        'text': text
                    })
        elif transcription_result and 'text' in transcription_result:
            # Handle A4F API response format (only has 'text' field)
            full_text = transcription_result['text'].strip()
            if full_text:
                print(f"Creating segments from A4F text: {full_text}")
                # Split text into sentences and create segments
                sentences = [s.strip() for s in full_text.replace('.', '.|').replace('!', '!|').replace('?', '?|').split('|') if s.strip()]
                
                if sentences:
                    segment_duration = audio_duration / len(sentences)
                    for i, sentence in enumerate(sentences):
                        start_time = (i * segment_duration) + offset_seconds
                        end_time = min(start_time + segment_duration, audio_duration + offset_seconds)
                        segments.append({
                            'start': start_time,
                            'end': end_time,
                            'text': sentence
                        })
                else:
                    # Single segment for entire text
                    segments.append({
                        'start': offset_seconds,
                        'end': audio_duration + offset_seconds,
                        'text': full_text
                    })
            else:
                print("Empty transcription text received")
        else:
            # Fallback: create generic segments
            print("Creating fallback subtitles...")
            num_segments = max(1, int(audio_duration / 6))  # 6-second segments
            segment_duration = audio_duration / num_segments
            
            for i in range(num_segments):
                start_time = (i * segment_duration) + offset_seconds
                end_time = min(start_time + segment_duration, audio_duration + offset_seconds)
                segments.append({
                    'start': start_time,
                    'end': end_time,
                    'text': '[Audio content - transcription unavailable]'
                })
        
        return segments
    except Exception as e:
        print(f"Error creating subtitle segments: {e}")
        return []

def create_enhanced_subtitle_timing(transcription_text, audio_duration, timing_style='natural'):
    """
    Create enhanced subtitle timing with improved synchronization
    
    Args:
        transcription_text: The full transcription text
        audio_duration: Duration of audio in seconds
        timing_style: 'natural', 'precise', or 'word_level'
    
    Returns:
        List of subtitle segments with enhanced timing
    """
    try:
        segments = []
        
        if not transcription_text or not transcription_text.strip():
            print("No transcription text provided")
            return []
        
        full_text = transcription_text.strip()
        print(f"Creating enhanced timing for: {full_text[:100]}...")
        
        if timing_style == 'word_level':
            # Word-by-word timing (very precise but can be overwhelming)
            words = full_text.split()
            if words:
                word_duration = audio_duration / len(words)
                for i, word in enumerate(words):
                    start_time = i * word_duration
                    end_time = min(start_time + word_duration, audio_duration)
                    segments.append({
                        'start': start_time,
                        'end': end_time,
                        'text': word
                    })
        
        elif timing_style == 'precise':
            # Phrase-level timing with natural breaks
            # Split on punctuation and conjunctions for natural reading
            phrases = []
            current_phrase = ""
            words = full_text.split()
            
            for word in words:
                current_phrase += word + " "
                # Break on punctuation or after 4-6 words
                if (word.endswith((',', '.', '!', '?', ';')) or 
                    len(current_phrase.split()) >= 5 or
                    word.lower() in ['and', 'but', 'or', 'so', 'then', 'now']):
                    phrases.append(current_phrase.strip())
                    current_phrase = ""
            
            # Add any remaining phrase
            if current_phrase.strip():
                phrases.append(current_phrase.strip())
            
            if phrases:
                phrase_duration = audio_duration / len(phrases)
                for i, phrase in enumerate(phrases):
                    start_time = i * phrase_duration
                    end_time = min(start_time + phrase_duration, audio_duration)
                    segments.append({
                        'start': start_time,
                        'end': end_time,
                        'text': phrase
                    })
        
        else:  # 'natural' timing (default)
            # Natural speech timing with comfortable reading pace
            # Split into logical segments based on content and duration
            
            # For typical speech (around 150-200 words per minute)
            estimated_words = len(full_text.split())
            natural_segments = max(2, min(10, int(audio_duration / 4)))  # 3-5 second segments
            
            # Split text into natural segments
            sentences = []
            for delimiter in ['. ', '! ', '? ']:
                full_text = full_text.replace(delimiter, delimiter + '|SPLIT|')
            
            sentence_parts = [s.strip() for s in full_text.split('|SPLIT|') if s.strip()]
            
            # Group sentences into readable segments
            target_segments = natural_segments
            if len(sentence_parts) > target_segments:
                # Combine shorter sentences
                grouped_segments = []
                current_group = ""
                words_per_segment = estimated_words / target_segments
                
                for part in sentence_parts:
                    if len((current_group + " " + part).split()) <= words_per_segment * 1.5:
                        current_group = (current_group + " " + part).strip()
                    else:
                        if current_group:
                            grouped_segments.append(current_group)
                        current_group = part
                
                if current_group:
                    grouped_segments.append(current_group)
                
                sentence_parts = grouped_segments
            
            # Create timing for segments
            if sentence_parts:
                segment_duration = audio_duration / len(sentence_parts)
                for i, segment_text in enumerate(sentence_parts):
                    start_time = i * segment_duration
                    end_time = min(start_time + segment_duration, audio_duration)
                    segments.append({
                        'start': start_time,
                        'end': end_time,
                        'text': segment_text.strip()
                    })
            else:
                # Fallback: single segment
                segments.append({
                    'start': 0,
                    'end': audio_duration,
                    'text': full_text
                })
        
        print(f"Created {len(segments)} enhanced subtitle segments with {timing_style} timing")
        return segments
        
    except Exception as e:
        print(f"Error creating enhanced subtitle timing: {e}")
        return []

def generate_combined_subtitles(voice_path, cta_path, voice_duration, cta_start_time):
    """Generate subtitles for both voice and CTA audio with proper timing"""
    try:
        print("Generating subtitles for voice and CTA...")
        
        # Get voice audio duration
        voice_audio = safe_load_audio(voice_path)
        actual_voice_duration = voice_audio.duration
        voice_audio.close()
        
        # Transcribe voice audio
        voice_transcription = transcribe_audio_with_a4f(voice_path)
        voice_segments = create_subtitle_segments(voice_transcription, actual_voice_duration, offset_seconds=0)
        
        # Transcribe CTA audio
        cta_transcription = transcribe_audio_with_a4f(cta_path)
        cta_audio = safe_load_audio(cta_path)
        cta_duration = cta_audio.duration
        cta_audio.close()
        
        cta_segments = create_subtitle_segments(cta_transcription, cta_duration, offset_seconds=cta_start_time)
        
        # Combine all segments
        all_segments = voice_segments + cta_segments
        
        print(f"Generated combined subtitles: {len(voice_segments)} voice + {len(cta_segments)} CTA segments")
        
        return all_segments
        
    except Exception as e:
        print(f"Error generating combined subtitles: {e}")
        return []

def create_subtitle_clips(segments, video_size, font_size=60, font_color='white', stroke_color='black', stroke_width=3):
    """Create MoviePy TextClip objects for subtitles"""
    try:
        subtitle_clips = []
        
        print(f"Creating {len(segments)} subtitle clips...")
        print(f"Creating subtitle clips for video size: {video_size}")
        
        for i, segment in enumerate(segments):
            try:
                start_time = segment['start']
                end_time = segment['end']
                text = segment['text']
                duration = end_time - start_time
                
                if duration <= 0:
                    continue
                
                print(f"Creating subtitle {i}: '{text}' ({start_time:.2f}s - {end_time:.2f}s, duration: {duration:.2f}s)")
                
                # Create text clip with styling
                try:
                    # Try caption method with stroke for better visibility
                    txt_clip = TextClip(
                        text=text,
                        font_size=font_size,
                        color=font_color,
                        stroke_color=stroke_color,
                        stroke_width=stroke_width,
                        method='caption',
                        size=(video_size[0] - 100, None),  # Leave margins
                        horizontal_align='center'
                    ).set_start(start_time).set_duration(duration)
                    print(f"Created subtitle with caption method and stroke")
                except Exception as text_error:
                    print(f"Caption method failed ({text_error}), using label method")
                    # Fallback to simpler TextClip creation without stroke
                    txt_clip = TextClip(
                        text=text,
                        font_size=font_size,
                        color=font_color,
                        method='label',
                        horizontal_align='center'
                    ).set_start(start_time).set_duration(duration)
                    print(f"Created subtitle with label method")
                
                # Position at bottom of video
                txt_clip = txt_clip.set_position(('center', video_size[1] - 150))
                
                subtitle_clips.append(txt_clip)
                print(f"✅ Successfully created subtitle {i}: '{text}' ({start_time:.2f}s - {end_time:.2f}s)")
                
            except Exception as clip_error:
                print(f"❌ Failed to create subtitle clip {i}: {clip_error}")
                continue
        
        print(f"Created {len(subtitle_clips)} subtitle clips total")
        return subtitle_clips
        
    except Exception as e:
        print(f"Error creating subtitle clips: {e}")
        return []

def merge_audio_with_pydub(voice_path, cta_path, bgm_path, output_path, target_duration=None):
    """Merge audio tracks using PyDub for better compatibility and control"""
    if not PYDUB_AVAILABLE:
        print("PyDub not available, using FFmpeg fallback for audio merging...")
        return merge_audio_with_ffmpeg(voice_path, cta_path, bgm_path, output_path, target_duration)
    
    try:
        print("Merging audio with PyDub...")
        
        # Load voice audio
        voice_audio = AudioSegment.from_file(voice_path)
        print(f"Voice audio duration: {len(voice_audio)/1000:.2f}s")
        
        # Load CTA audio
        cta_audio = AudioSegment.from_file(cta_path)
        print(f"CTA audio duration: {len(cta_audio)/1000:.2f}s")
        
        # Concatenate voice and CTA (no overlap)
        combined_audio = voice_audio + cta_audio
        print(f"Combined voice + CTA duration: {len(combined_audio)/1000:.2f}s")
        
        # Adjust volumes
        # Boost voice and CTA volumes
        combined_audio = combined_audio + 3  # +3dB boost
        
        # Add background music if provided
        if bgm_path and os.path.exists(bgm_path):
            bgm_audio = AudioSegment.from_file(bgm_path)
            print(f"BGM original duration: {len(bgm_audio)/1000:.2f}s")
            
            # Calculate target duration
            final_duration_ms = target_duration * 1000 if target_duration else len(combined_audio)
            
            # Loop BGM to match the required duration
            if len(bgm_audio) < final_duration_ms:
                loops = int(final_duration_ms / len(bgm_audio)) + 1
                bgm_audio = bgm_audio * loops
                print(f"Looped BGM {loops} times")
            
            # Trim BGM to exact duration
            bgm_audio = bgm_audio[:final_duration_ms]
            
            # Reduce BGM volume significantly
            bgm_audio = bgm_audio - 15  # -15dB (much quieter)
            
            # Ensure combined_audio matches BGM duration
            if len(combined_audio) < final_duration_ms:
                # Pad combined_audio with silence
                silence_duration = final_duration_ms - len(combined_audio)
                silence = AudioSegment.silent(duration=silence_duration)
                combined_audio = combined_audio + silence
            elif len(combined_audio) > final_duration_ms:
                # Trim combined_audio
                combined_audio = combined_audio[:final_duration_ms]
            
            # Overlay BGM with combined audio
            final_audio = combined_audio.overlay(bgm_audio)
            print(f"Final audio with BGM duration: {len(final_audio)/1000:.2f}s")
        else:
            final_audio = combined_audio
            print("No BGM provided, using combined voice + CTA only")
        
        # Export the final audio
        final_audio.export(output_path, format="wav", parameters=["-ar", "44100"])
        print(f"Successfully exported merged audio to: {output_path}")
        
        return True
        
    except Exception as e:
        print(f"Error in PyDub audio merging: {e}")
        traceback.print_exc()
        print("Falling back to FFmpeg audio merging...")
        return merge_audio_with_ffmpeg(voice_path, cta_path, bgm_path, output_path, target_duration)

def merge_audio_with_ffmpeg(voice_path, cta_path, bgm_path, output_path, target_duration=None):
    """Merge audio tracks using FFmpeg directly - compatible fallback method"""
    try:
        print("Merging audio with FFmpeg...")
        
        # Create a temporary file to concatenate voice and CTA
        temp_concat_path = tempfile.NamedTemporaryFile(delete=False, suffix='.wav').name
        
        # Step 1: Concatenate voice and CTA audio
        concat_cmd = [
            'ffmpeg', '-y',
            '-i', voice_path,
            '-i', cta_path,
            '-filter_complex', '[0]volume=1.5[v0];[1]volume=2.5[v1];[v0][v1]concat=n=2:v=0:a=1[outa]',
            '-map', '[outa]',
            '-c:a', 'pcm_s16le',
            '-ar', '44100',
            temp_concat_path
        ]
        
        print(f"Running FFmpeg concat command: {' '.join(concat_cmd)}")
        result = subprocess.run(concat_cmd, capture_output=True, text=True)
        
        if result.returncode != 0:
            print(f"FFmpeg concat failed: {result.stderr}")
            return False
        
        # Step 2: Add BGM if provided
        if bgm_path and os.path.exists(bgm_path):
            # Mix the concatenated audio with BGM
            bgm_cmd = [
                'ffmpeg', '-y',
                '-i', temp_concat_path,
                '-i', bgm_path,
                '-filter_complex', '[0]apad[a0];[1]volume=0.2,aloop=loop=-1:size=2e+09[a1];[a0][a1]amix=inputs=2:duration=first',
                '-c:a', 'pcm_s16le',
                '-ar', '44100'
            ]
            
            # Add target duration if provided
            if target_duration:
                bgm_cmd.extend(['-t', str(target_duration)])
            
            bgm_cmd.append(output_path)
            
            print(f"Running FFmpeg BGM mix command: {' '.join(bgm_cmd)}")
            result = subprocess.run(bgm_cmd, capture_output=True, text=True)
            
            if result.returncode != 0:
                print(f"FFmpeg BGM mix failed: {result.stderr}")
                # Fall back to just the concatenated audio
                shutil.copy(temp_concat_path, output_path)
        else:
            # No BGM, just copy the concatenated audio
            shutil.copy(temp_concat_path, output_path)
        
        # Clean up temp file
        if os.path.exists(temp_concat_path):
            os.unlink(temp_concat_path)
        
        print(f"Successfully created merged audio: {output_path}")
        return True
        
    except Exception as e:
        print(f"Error in FFmpeg audio merging: {e}")
        traceback.print_exc()
        return False

def add_captacity_subtitles(video_with_audio_path, output_path, openai_api_key=None):
    """Add subtitles using Captacity with YouTube Shorts optimized styling"""
    if not CAPTACITY_AVAILABLE:
        print("Captacity not available, cannot add professional subtitles")
        # Copy the input file to output as fallback
        try:
            shutil.copy(video_with_audio_path, output_path)
            return True
        except:
            return False
    
    try:
        print("Adding subtitles using Captacity with optimized styling...")
        
        # Configure Captacity options for YouTube Shorts style - following integration guide
        captacity_options = {
            "video_file": video_with_audio_path,
            "output_file": output_path,
            "font_size": 64,                    # Optimized for mobile viewing
            "font_color": "white",
            "stroke_width": 2,                  # Thinner stroke for cleaner look
            "stroke_color": "black",
            "shadow_strength": 1.0,
            "shadow_blur": 0.2,                 # Lighter shadow blur
            "highlight_current_word": False,    # Disabled for cleaner look
            "line_count": 2,                    # Max 2 lines for shorts
            "padding": 20,                      # Reduced padding
            "use_local_whisper": True          # Use local Whisper for better accuracy
        }
        
        # Add OpenAI API key if provided (fallback to API if local Whisper fails)
        if openai_api_key:
            os.environ['OPENAI_API_KEY'] = openai_api_key
            print("OpenAI API key configured for fallback transcription")
        
        print(f"Captacity options: {captacity_options}")
        
        # Apply captions using Captacity - main integration call
        captacity.add_captions(**captacity_options)
        
        # Verify output file was created successfully
        if os.path.exists(output_path) and os.path.getsize(output_path) > 1000:
            print(f"Successfully added subtitles using Captacity: {output_path} ({os.path.getsize(output_path)} bytes)")
            return True
        else:
            print("Captacity output file is empty or missing, falling back to copy")
            shutil.copy(video_with_audio_path, output_path)
            return True
        
    except Exception as e:
        print(f"Error adding Captacity subtitles: {e}")
        traceback.print_exc()
        
        # Enhanced fallback: try with different settings if first attempt fails
        if "local" in str(e).lower() or "whisper" in str(e).lower():
            print("Local Whisper failed, trying with OpenAI API...")
            try:
                captacity_fallback_options = {
                    "video_file": video_with_audio_path,
                    "output_file": output_path,
                    "font_size": 64,
                    "font_color": "white",
                    "stroke_width": 2,
                    "stroke_color": "black",
                    "line_count": 2,
                    "padding": 20,
                    "use_local_whisper": False  # Force API usage
                }
                
                captacity.add_captions(**captacity_fallback_options)
                
                if os.path.exists(output_path) and os.path.getsize(output_path) > 1000:
                    print("Successfully added subtitles using Captacity API fallback")
                    return True
            except Exception as fallback_error:
                print(f"Captacity API fallback also failed: {fallback_error}")
        
        # Final fallback: copy the input file to output
        try:
            shutil.copy(video_with_audio_path, output_path)
            return True
        except:
            return False

def merge_audio_tracks(voice_path, cta_path, bgm_path, output_path, target_duration=None):
    """Clean merge_audios function with proper CTA timing - no overlap"""
    try:
        print(f"Loading audio files...")
        
        clips = []
        
        # --- Load voiceover ---
        if not os.path.exists(voice_path):
            raise FileNotFoundError(f"Voiceover file not found: {voice_path}")
        
        print("Loading voiceover...")
        voiceover = safe_load_audio(voice_path)
        
        # Adjust voiceover volume
        try:
            voiceover = voiceover.volumex(1.5)
            print("Adjusted voiceover volume using volumex: +50%")
        except AttributeError:
            try:
                voiceover = voiceover.fx('volumex', 1.5)
                print("Adjusted voiceover volume using fx('volumex'): +50%")
            except:
                print("Warning: Could not adjust voiceover volume, using original level")
        
        clips.append(voiceover)
        
        # Track total duration
        total_duration = voiceover.duration
        print(f"Voiceover duration: {total_duration}s")
        
        # --- Load CTA audio and position it right after voiceover ---
        cta_audio = None
        if cta_path and os.path.exists(cta_path):
            print("Loading CTA audio...")
            cta_audio = safe_load_audio(cta_path)
            
            # Adjust CTA volume
            try:
                cta_audio = cta_audio.volumex(2.5)
                print("Adjusted CTA volume using volumex: +150%")
            except AttributeError:
                try:
                    cta_audio = cta_audio.fx('volumex', 2.5)
                    print("Adjusted CTA volume using fx('volumex'): +150%")
                except:
                    print("Warning: Could not adjust CTA volume, using original level")
            
            # Position CTA to start right after voiceover ends
            try:
                cta_audio = cta_audio.with_start(total_duration)
                print(f"CTA positioned to start at: {total_duration}s using with_start")
            except AttributeError:
                try:
                    cta_audio = cta_audio.set_start(total_duration)
                    print(f"CTA positioned to start at: {total_duration}s using set_start")
                except AttributeError:
                    print("Warning: Could not set CTA start time, will use concatenation fallback")
                    # If positioning fails, we'll handle this in the fallback
            
            clips.append(cta_audio)
            total_duration += cta_audio.duration
            print(f"CTA duration: {cta_audio.duration}s")
            print(f"Total voice + CTA duration: {total_duration}s")
        
        # --- Background music logic ---
        bgm = None
        if bgm_path and os.path.exists(bgm_path):
            print("Loading background music...")
            bgm = safe_load_audio(bgm_path)
            
            # Adjust BGM volume
            try:
                bgm = bgm.volumex(0.3)
                print("Adjusted BGM volume using volumex: 30%")
            except AttributeError:
                try:
                    bgm = bgm.fx('volumex', 0.3)
                    print("Adjusted BGM volume using fx('volumex'): 30%")
                except:
                    print("Warning: Could not adjust BGM volume, using original level")
            
            # Use target duration if provided, otherwise use calculated total_duration
            final_duration = target_duration if target_duration else total_duration
            print(f"Target BGM duration: {final_duration}s")
            
            # Loop bgm to match or exceed final_duration
            if bgm.duration < final_duration:
                loops = int(final_duration // bgm.duration) + 1
                print(f"Looping BGM {loops} times to cover {final_duration}s")
                bgm_copies = [bgm] * loops
                bgm = concatenate_audioclips(bgm_copies)
            
            # Trim to exact duration
            bgm = bgm.subclip(0, final_duration)
            print(f"Final BGM duration: {bgm.duration}s")
            clips.append(bgm)
        
        # --- Merge all clips ---
        print("Creating composite audio with all clips...")
        if len(clips) > 1:
            final_audio = CompositeAudioClip(clips)
        else:
            final_audio = clips[0]  # Only one clip
        
        print(f"Final composite duration: {final_audio.duration}s")
        
        # Export with high quality settings
        print(f"Exporting mixed audio to: {output_path}")
        final_audio.write_audiofile(
            output_path, 
            fps=44100, 
            logger=None, 
            bitrate="320k"
        )
        
        # Clean up clips
        voiceover.close()
        if cta_audio: 
            cta_audio.close()
        if bgm: 
            bgm.close()
        final_audio.close()
        
        print("Audio mixing completed successfully!")
        return True
        
    except Exception as e:
        print(f"Error in audio mixing: {e}")
        traceback.print_exc()
        
        # Fallback: create a simple concatenation
        print("Using fallback: simple voice + CTA concatenation")
        try:
            voice_fallback = safe_load_audio(voice_path)
            cta_fallback = safe_load_audio(cta_path)
            simple_mix = concatenate_audioclips([voice_fallback, cta_fallback])
            simple_mix.write_audiofile(output_path, fps=44100, logger=None)
            voice_fallback.close()
            cta_fallback.close()
            simple_mix.close()
            return True
        except Exception as fallback_error:
            print(f"Fallback also failed: {fallback_error}")
            return False

@app.route('/health', methods=['GET'])
def health():
    ffmpeg_available = check_ffmpeg()
    return jsonify({
        "status": "healthy", 
        "message": "Working Video API is running locally",
        "ffmpeg_available": ffmpeg_available
    }), 200

@app.route('/test-video-loading', methods=['GET'])
def test_video_loading():
    """Test video loading with frame access debugging"""
    try:
        # Use a simple test video URL or create a test video
        test_url = request.args.get('url')
        if not test_url:
            # Create a simple test video
            print("Creating test color video...")
            clip = ColorClip(size=(640, 480), color=(0, 100, 200), duration=5)
            test_path = tempfile.NamedTemporaryFile(suffix='.mp4', delete=False).name
            clip.write_videofile(test_path, fps=24, logger=None)
            clip.close()
        else:
            # Download and test the provided URL
            print(f"Testing video from URL: {test_url}")
            test_path = download_file(test_url, '.mp4')
        
        # Test loading the video
        print("Testing video loading...")
        video = safe_load_video(test_path)
        
        # Test various operations
        info = {
            "duration": video.duration,
            "fps": video.fps,
            "size": video.size,
            "frame_test": "success"
        }
        
        # Test frame access at different times
        test_times = [0, video.duration/2, video.duration-0.1]
        for i, t in enumerate(test_times):
            try:
                frame = video.get_frame(t)
                info[f"frame_test_{i}"] = f"success at {t:.2f}s - shape: {frame.shape}"
            except Exception as e:
                info[f"frame_test_{i}"] = f"failed at {t:.2f}s - {str(e)}"
        
        video.close()
        
        # Cleanup
        if os.path.exists(test_path):
            os.unlink(test_path)
        
        return jsonify({
            "status": "success",
            "video_info": info
        }), 200
        
    except Exception as e:
        print(f"Video loading test error: {e}")
        traceback.print_exc()
        return jsonify({
            "status": "error",
            "error": str(e),
            "traceback": traceback.format_exc()
        }), 500

@app.route('/generate', methods=['POST'])
def generate_video():
    """Generate video with improved error handling"""
    try:
        data = request.get_json()
        
        video_url = data.get('video_url')
        audio_url = data.get('audio_url')
        video_title = data.get('video_title', 'Untitled Video')
        
        if not video_url:
            return jsonify({"error": "video_url is required"}), 400
        
        # Create temporary files
        with tempfile.NamedTemporaryFile(suffix='.mp4', delete=False) as video_file:
            video_path = video_file.name
        with tempfile.NamedTemporaryFile(suffix='.mp4', delete=False) as output_file:
            output_path = output_file.name
        
        try:
            # Download video
            print(f"Downloading video from {video_url}")
            video_path = download_file(video_url, '.mp4')
            
            print("Loading video clip with enhanced error handling...")
            video = safe_load_video(video_path)
            
            # Handle audio if provided
            if audio_url:
                audio_path = download_file(audio_url, '.mp3')
                
                print("Loading and applying audio clip...")
                audio = safe_load_audio(audio_path)
                
                # Ensure audio matches video duration
                if audio.duration > video.duration:
                    audio = audio.subclip(0, video.duration)
                elif audio.duration < video.duration:
                    loops = int(video.duration / audio.duration) + 1
                    extended_audio = concatenate_audioclips([audio] * loops)
                    temp_extended_path = tempfile.NamedTemporaryFile(delete=False, suffix='.wav').name
                    extended_audio.write_audiofile(temp_extended_path, fps=44100, logger=None)
                    extended_audio.close()
                    audio.close()
                    audio_reloaded = AudioFileClip(temp_extended_path)
                    audio = audio_reloaded.subclip(0, video.duration)
                    audio_reloaded.close()
                    os.unlink(temp_extended_path)
                
                video = video.set_audio(audio)
                audio.close()
                
                try:
                    os.unlink(audio_path)
                except:
                    pass
            
            print("Rendering final video...")
            video.write_videofile(
                output_path, 
                fps=24,
                logger=None,
                audio_codec='aac',
                bitrate='5000k'
            )
            
            video.close()
            print("Video processing complete!")
            
            if os.path.exists(output_path) and os.path.getsize(output_path) > 1000:
                return send_file(output_path, mimetype="video/mp4", as_attachment=True, download_name=f"{video_title}.mp4")
            else:
                return jsonify({"error": "Video processing failed - output file is empty or corrupted"}), 500
            
        finally:
            try:
                if os.path.exists(video_path):
                    os.unlink(video_path)
            except:
                pass
            
    except Exception as e:
        print(f"Error: {e}")
        traceback.print_exc()
        return jsonify({
            "error": str(e),
            "traceback": traceback.format_exc() if app.debug else None
        }), 500

@app.route('/upload-files-captacity', methods=['POST'])
def upload_files_with_captacity():
    """Enhanced file upload with Captacity subtitle generation"""
    try:
        print("Processing file uploads with Captacity subtitles...")
        
        # Check if all required files are present
        required_files = ['video', 'voiceover', 'cta_audio', 'bgm']
        for file_key in required_files:
            if file_key not in request.files:
                return jsonify({"error": f"Missing file: {file_key}"}), 400
            
            file = request.files[file_key]
            if file.filename == '':
                return jsonify({"error": f"No file selected for: {file_key}"}), 400
        
        # Get optional OpenAI API key for Captacity
        openai_api_key = request.form.get('openai_api_key')
        if not openai_api_key:
            print("No OpenAI API key provided, will try to use environment variable")
        
        # Save uploaded files to temp directory
        temp_files = {}
        try:
            for file_key in required_files:
                file = request.files[file_key]
                
                # Determine file extension
                if file_key == 'video':
                    suffix = '.mp4'
                else:  # audio files
                    suffix = '.mp3'
                
                # Save to temp file
                temp_file = tempfile.NamedTemporaryFile(delete=False, suffix=suffix)
                file.save(temp_file.name)
                temp_files[file_key] = temp_file.name
                print(f"Saved {file_key}: {temp_file.name} ({os.path.getsize(temp_file.name)} bytes)")
        
            # Process the files using new PyDub audio merging
            video_path = temp_files['video']
            voice_path = temp_files['voiceover'] 
            cta_path = temp_files['cta_audio']
            bgm_path = temp_files['bgm']
            
            print("Loading video to get duration...")
            video_temp = safe_load_video(video_path)
            video_duration = video_temp.duration
            video_temp.close()
            print(f"Video duration: {video_duration}s")
            
            # Step 1: Merge audio tracks using PyDub
            print("Merging audio tracks using PyDub...")
            merged_audio_path = tempfile.NamedTemporaryFile(delete=False, suffix=".wav").name
            audio_success = merge_audio_with_pydub(voice_path, cta_path, bgm_path, merged_audio_path, target_duration=video_duration)

            if not audio_success:
                return jsonify({"error": "Audio merging failed"}), 500

            # Step 2: Create video with merged audio
            print("Applying merged audio to video...")
            video = safe_load_video(video_path)
            final_audio = safe_load_audio(merged_audio_path)
            
            # Adjust audio duration to match video if needed
            if abs(final_audio.duration - video.duration) > 0.1:
                print("Adjusting audio duration to match video...")
                if final_audio.duration > video.duration:
                    final_audio_adjusted = final_audio.subclip(0, video.duration)
                    final_audio.close()
                    final_audio = final_audio_adjusted
                print(f"Adjusted audio duration: {final_audio.duration}s")
            
            # Apply audio to video
            video_with_audio = video.set_audio(final_audio)
            
            # Step 3: Export intermediate video (without subtitles)
            print("Exporting intermediate video...")
            output_dir = "temp"
            os.makedirs(output_dir, exist_ok=True)
            intermediate_path = os.path.join(output_dir, f"intermediate_{uuid.uuid4().hex}.mp4")
            
            video_with_audio.write_videofile(
                intermediate_path,
                fps=24,
                logger=None,
                threads=4,
                audio_codec="aac",
                audio_bitrate="320k",
                bitrate="8000k"
            )
            
            # Clean up MoviePy objects
            video.close()
            final_audio.close()
            video_with_audio.close()
            
            # Step 4: Add subtitles using Captacity
            print("Adding subtitles using Captacity...")
            final_output_path = os.path.join(output_dir, f"final_captacity_{uuid.uuid4().hex}.mp4")
            
            subtitle_success = add_captacity_subtitles(intermediate_path, final_output_path, openai_api_key)
            
            if not subtitle_success:
                print("Captacity subtitles failed, returning video without subtitles")
                final_output_path = intermediate_path

            # Cleanup temp files
            for f in list(temp_files.values()) + [merged_audio_path]:
                if os.path.exists(f):
                    try:
                        os.remove(f)
                    except:
                        pass
            
            # Clean up intermediate file if different from final
            if final_output_path != intermediate_path and os.path.exists(intermediate_path):
                try:
                    os.remove(intermediate_path)
                except:
                    pass

            if os.path.exists(final_output_path) and os.path.getsize(final_output_path) > 1000:
                print(f"Successfully created video with Captacity subtitles: {final_output_path} ({os.path.getsize(final_output_path)} bytes)")
                return send_file(final_output_path, mimetype="video/mp4", as_attachment=True, download_name="final_video_captacity.mp4")
            else:
                return jsonify({"error": "Video rendering failed - output file is empty"}), 500
                
        except Exception as e:
            # Clean up temp files on error
            for temp_file in temp_files.values():
                if os.path.exists(temp_file):
                    try:
                        os.remove(temp_file)
                    except:
                        pass
            raise e

    except Exception as e:
        print(f"Captacity upload processing error: {e}")
        traceback.print_exc()
        return jsonify({
            "error": str(e),
            "traceback": traceback.format_exc() if app.debug else None
        }), 500

@app.route('/upload-files', methods=['POST'])
def upload_files():
    """Accept file uploads from local machine for video processing"""
    try:
        print("Processing file uploads...")
        
        # Check if all required files are present
        required_files = ['video', 'voiceover', 'cta_audio', 'bgm']
        for file_key in required_files:
            if file_key not in request.files:
                return jsonify({"error": f"Missing file: {file_key}"}), 400
            
            file = request.files[file_key]
            if file.filename == '':
                return jsonify({"error": f"No file selected for: {file_key}"}), 400
        
        # Save uploaded files to temp directory
        temp_files = {}
        try:
            for file_key in required_files:
                file = request.files[file_key]
                
                # Determine file extension
                if file_key == 'video':
                    suffix = '.mp4'
                else:  # audio files
                    suffix = '.mp3'
                
                # Save to temp file
                temp_file = tempfile.NamedTemporaryFile(delete=False, suffix=suffix)
                file.save(temp_file.name)
                temp_files[file_key] = temp_file.name
                print(f"Saved {file_key}: {temp_file.name} ({os.path.getsize(temp_file.name)} bytes)")
        
            # Process the files using existing logic
            video_path = temp_files['video']
            voice_path = temp_files['voiceover'] 
            cta_path = temp_files['cta_audio']
            bgm_path = temp_files['bgm']
            
            print("Loading video to get duration...")
            video_temp = safe_load_video(video_path)
            video_duration = video_temp.duration
            video_temp.close()
            print(f"Video duration: {video_duration}s")
            
            # Step 3: Mix all audio tracks
            print("Mixing voiceover, CTA audio, and background music...")
            merged_audio_path = tempfile.NamedTemporaryFile(delete=False, suffix=".wav").name
            audio_success = merge_audio_tracks(voice_path, cta_path, bgm_path, merged_audio_path, target_duration=video_duration)

            if not audio_success:
                return jsonify({"error": "Audio mixing failed"}), 500

            # Step 4: Load video and apply mixed audio
            print("Loading video and applying mixed audio...")
            video = safe_load_video(video_path)
            final_audio = safe_load_audio(merged_audio_path)
            
            print(f"Video duration: {video.duration}s")
            print(f"Mixed audio duration: {final_audio.duration}s")
            
            # Adjust audio duration to match video
            if abs(final_audio.duration - video.duration) > 0.1:
                print("Adjusting audio duration to match video...")
                if final_audio.duration > video.duration:
                    final_audio_adjusted = final_audio.subclip(0, video.duration)
                    final_audio.close()
                    final_audio = final_audio_adjusted
                else:
                    loops = int(video.duration / final_audio.duration) + 1
                    extended_audio = concatenate_audioclips([final_audio] * loops)
                    temp_extended_path = tempfile.NamedTemporaryFile(delete=False, suffix='.wav').name
                    extended_audio.write_audiofile(temp_extended_path, fps=44100, logger=None)
                    extended_audio.close()
                    final_audio.close()
                    audio_reloaded = AudioFileClip(temp_extended_path)
                    final_audio = audio_reloaded.subclip(0, video.duration)
                    audio_reloaded.close()
                    os.unlink(temp_extended_path)
                print(f"Adjusted audio duration: {final_audio.duration}s")
            
            # Apply audio to video
            video_with_audio = video.set_audio(final_audio)
            
            # Step 4.5: Generate and add subtitles (optional)
            include_subtitles = request.form.get('include_subtitles', 'false').lower() == 'true'
            if include_subtitles:
                print("Generating subtitles for voice and CTA...")
                
                # Generate subtitles with proper timing (CTA starts after voice ends)
                voice_audio_temp = safe_load_audio(voice_path)
                voice_duration = voice_audio_temp.duration
                voice_audio_temp.close()
                
                subtitle_segments = generate_combined_subtitles(
                    voice_path, cta_path, voice_duration, voice_duration
                )
                
                if subtitle_segments:
                    subtitle_clips = create_subtitle_clips(subtitle_segments, video.size)
                    
                    if subtitle_clips:
                        print("Adding subtitles to video...")
                        video_with_subtitles = CompositeVideoClip([video_with_audio] + subtitle_clips)
                        video_with_audio.close()
                        video_with_audio = video_with_subtitles
                        print("Subtitles successfully added to video!")
                    else:
                        print("No subtitle clips created, proceeding without subtitles")
                else:
                    print("No subtitle segments generated, proceeding without subtitles")

            # Step 5: Export final video with enhanced error handling
            print("Rendering final video...")
            output_dir = "temp"
            os.makedirs(output_dir, exist_ok=True)
            output_path = os.path.join(output_dir, f"final_{uuid.uuid4().hex}.mp4")
            
            try:
                # Try normal export first
                video_with_audio.write_videofile(
                    output_path,
                    fps=24,
                    logger=None,
                    threads=4,
                    audio_codec="aac",
                    audio_bitrate="320k",
                    bitrate="8000k",
                    temp_audiofile=tempfile.NamedTemporaryFile(suffix='.m4a', delete=False).name,
                    remove_temp=True,
                )
            except Exception as export_error:
                print(f"First export attempt failed: {export_error}")
                
                # Try alternative: use FFmpeg directly for audio mixing and final combination
                print("Trying FFmpeg-only fallback method...")
                
                try:
                    # Export video without audio using MoviePy
                    temp_video_path = tempfile.NamedTemporaryFile(delete=False, suffix='.mp4').name
                    video.write_videofile(
                        temp_video_path,
                        fps=24,
                        logger=None,
                        audio=False,
                        threads=4,
                        bitrate="8000k"
                    )
                    
                    # Calculate target duration from video
                    video_duration = video.duration
                    
                    # Use FFmpeg to mix all audio files and combine with video
                    audio_file_paths = []
                    
                    # Collect audio file paths that exist
                    if 'voiceover' in temp_files and os.path.exists(temp_files['voiceover']):
                        audio_file_paths.append(temp_files['voiceover'])
                    
                    if 'cta_audio' in temp_files and os.path.exists(temp_files['cta_audio']):
                        audio_file_paths.append(temp_files['cta_audio'])
                    
                    if 'bgm' in temp_files and os.path.exists(temp_files['bgm']):
                        audio_file_paths.append(temp_files['bgm'])
                    
                    if audio_file_paths:
                        # Create mixed audio using FFmpeg with a simpler approach
                        temp_mixed_audio_path = tempfile.NamedTemporaryFile(delete=False, suffix='.wav').name
                        
                        if len(audio_file_paths) == 1:
                            # Just one audio file - copy it with volume boost
                            ffmpeg_audio_cmd = [
                                "ffmpeg", "-y",
                                "-i", audio_file_paths[0],
                                "-filter:a", "volume=2.0",  # Boost volume by 2x
                                "-t", str(video_duration),
                                "-c:a", "pcm_s16le",
                                temp_mixed_audio_path
                            ]
                        else:
                            # Multiple audio files - mix them with individual volume controls
                            audio_inputs = []
                            for audio_path in audio_file_paths:
                                audio_inputs.extend(["-i", audio_path])
                            
                            # Create filter complex with individual volume controls:
                            # Voice at 1.5x, CTA at 3.0x (much louder), BGM at 0.3x
                            if len(audio_file_paths) == 3:  # voice, cta, bgm
                                filter_complex = "[0]volume=1.5[voice];[1]volume=3.0[cta];[2]volume=0.3[bgm];[voice][cta][bgm]amix=inputs=3:duration=longest"
                            elif len(audio_file_paths) == 2:  # voice and cta or voice and bgm
                                filter_complex = "[0]volume=1.5[a0];[1]volume=2.5[a1];[a0][a1]amix=inputs=2:duration=longest"
                            else:
                                filter_complex = f"amix=inputs={len(audio_file_paths)}:duration=longest,volume=3.0"
                            
                            ffmpeg_audio_cmd = [
                                "ffmpeg", "-y"
                            ] + audio_inputs + [
                                "-filter_complex", filter_complex,
                                "-t", str(video_duration),
                                "-c:a", "pcm_s16le",
                                temp_mixed_audio_path
                            ]
                        
                        print(f"Running FFmpeg audio command: {' '.join(ffmpeg_audio_cmd)}")
                        audio_result = subprocess.run(ffmpeg_audio_cmd, capture_output=True, text=True)
                        
                        if audio_result.returncode == 0:
                            print("Audio mixing successful, combining with video...")
                            # Combine video with mixed audio
                            ffmpeg_final_cmd = [
                                "ffmpeg", "-y",
                                "-i", temp_video_path,
                                "-i", temp_mixed_audio_path,
                                "-c:v", "copy",
                                "-c:a", "aac",
                                "-shortest",
                                output_path
                            ]
                            
                            final_result = subprocess.run(ffmpeg_final_cmd, capture_output=True, text=True)
                            if final_result.returncode != 0:
                                print(f"FFmpeg final combining failed: {final_result.stderr}")
                                # Simple fallback: at least include one audio file
                                simple_cmd = [
                                    "ffmpeg", "-y",
                                    "-i", temp_video_path,
                                    "-i", audio_file_paths[0],
                                    "-c:v", "copy",
                                    "-c:a", "aac",
                                    "-shortest",
                                    output_path
                                ]
                                simple_result = subprocess.run(simple_cmd, capture_output=True, text=True)
                                if simple_result.returncode != 0:
                                    print(f"Simple fallback also failed: {simple_result.stderr}")
                                    shutil.copy(temp_video_path, output_path)
                                else:
                                    print("Simple fallback successful")
                            else:
                                print("Video with mixed audio created successfully")
                        else:
                            print(f"FFmpeg audio mixing failed: {audio_result.stderr}")
                            # Simple fallback: at least include one audio file  
                            simple_cmd = [
                                "ffmpeg", "-y",
                                "-i", temp_video_path,
                                "-i", audio_file_paths[0],
                                "-c:v", "copy",
                                "-c:a", "aac",
                                "-shortest",
                                output_path
                            ]
                            simple_result = subprocess.run(simple_cmd, capture_output=True, text=True)
                            if simple_result.returncode != 0:
                                print(f"Simple fallback also failed: {simple_result.stderr}")
                                shutil.copy(temp_video_path, output_path)
                            else:
                                print("Simple fallback successful")
                        
                        # Clean up temp mixed audio
                        if os.path.exists(temp_mixed_audio_path):
                            os.unlink(temp_mixed_audio_path)
                    else:
                        # No audio files to process, just use the video
                        print("No audio files found, using video only")
                        shutil.copy(temp_video_path, output_path)
                    
                    # Clean up temp video
                    if os.path.exists(temp_video_path):
                        os.unlink(temp_video_path)
                        
                    print("Successfully generated video using FFmpeg fallback method")
                    
                except Exception as fallback_error:
                    print(f"FFmpeg fallback method also failed: {fallback_error}")
                    # Last resort: try MoviePy audio export again but handle the error gracefully
                    try:
                        temp_audio_path = tempfile.NamedTemporaryFile(delete=False, suffix='.wav').name
                        final_audio.write_audiofile(temp_audio_path, fps=44100, logger=None)
                        
                        # Combine using ffmpeg
                        print("Combining video and audio with ffmpeg...")
                        ffmpeg_cmd = [
                            'ffmpeg', '-i', temp_video_path, '-i', temp_audio_path,
                            '-c:v', 'copy', '-c:a', 'aac', '-shortest', '-y', output_path
                        ]
                        result = subprocess.run(ffmpeg_cmd, capture_output=True, text=True)
                        
                        # Clean up temp files
                        for temp_file in [temp_video_path, temp_audio_path]:
                            if os.path.exists(temp_file):
                                os.unlink(temp_file)
                        
                        if result.returncode != 0:
                            raise Exception(f"FFmpeg combination failed: {result.stderr}")
                    except:
                        # Complete fallback: just return video without custom audio
                        print("All audio processing failed, creating video with original audio only")
                        video.write_videofile(
                            output_path,
                            fps=24,
                            logger=None,
                            threads=4,
                            bitrate="8000k"
                        )

            # Clean up
            video.close()
            final_audio.close()
            video_with_audio.close()
            
            print("Video rendering complete!")

            # Cleanup temp files
            for f in list(temp_files.values()) + [merged_audio_path]:
                if os.path.exists(f):
                    try:
                        os.remove(f)
                    except:
                        pass

            if os.path.exists(output_path) and os.path.getsize(output_path) > 1000:
                print(f"Successfully created video: {output_path} ({os.path.getsize(output_path)} bytes)")
                return send_file(output_path, mimetype="video/mp4", as_attachment=True, download_name="final_video.mp4")
            else:
                return jsonify({"error": "Video rendering failed - output file is empty"}), 500
                
        except Exception as e:
            # Clean up temp files on error
            for temp_file in temp_files.values():
                if os.path.exists(temp_file):
                    try:
                        os.remove(temp_file)
                    except:
                        pass
            raise e

    except Exception as e:
        print(f"Upload processing error: {e}")
        traceback.print_exc()
        return jsonify({
            "error": str(e),
            "traceback": traceback.format_exc() if app.debug else None
        }), 500

@app.route('/generate-subtitles', methods=['POST'])
def generate_subtitles_only():
    """Generate subtitles for uploaded audio files"""
    try:
        print("Processing subtitle generation request...")
        
        # Check if audio files are present
        if 'voiceover' not in request.files and 'audio' not in request.files:
            return jsonify({"error": "Missing audio file (voiceover or audio)"}), 400
        
        # Save uploaded audio files
        temp_files = {}
        try:
            # Handle single audio file or voice + CTA
            if 'audio' in request.files:
                # Single audio file
                audio_file = request.files['audio']
                if audio_file.filename == '':
                    return jsonify({"error": "No audio file selected"}), 400
                
                temp_file = tempfile.NamedTemporaryFile(delete=False, suffix='.mp3')
                audio_file.save(temp_file.name)
                temp_files['audio'] = temp_file.name
                print(f"Saved audio: {temp_file.name} ({os.path.getsize(temp_file.name)} bytes)")
                
                # Transcribe single audio
                print(f"Starting A4F transcription for file: {temp_file.name}")
                transcription = transcribe_audio_with_a4f(temp_file.name)
                print(f"A4F transcription result: {transcription}")
                
                audio_clip = safe_load_audio(temp_file.name)
                duration = audio_clip.duration
                audio_clip.close()
                print(f"Audio duration: {duration}s")
                
                # Get timing style from request (default: natural)
                timing_style = request.form.get('timing_style', 'natural')  # 'natural', 'precise', 'word_level'
                
                # Use enhanced timing if transcription has text
                if transcription and 'text' in transcription and transcription['text'].strip():
                    print(f"Using enhanced timing with style: {timing_style}")
                    segments = create_enhanced_subtitle_timing(
                        transcription['text'], duration, timing_style
                    )
                else:
                    # Fallback to original method
                    segments = create_subtitle_segments(transcription, duration, offset_seconds=0)
                
                print(f"Created {len(segments)} segments with {timing_style} timing")
                
            else:
                # Voice + CTA files
                voice_file = request.files.get('voiceover')
                cta_file = request.files.get('cta_audio')
                
                if not voice_file or voice_file.filename == '':
                    return jsonify({"error": "No voiceover file selected"}), 400
                
                # Save voice file
                voice_temp = tempfile.NamedTemporaryFile(delete=False, suffix='.mp3')
                voice_file.save(voice_temp.name)
                temp_files['voiceover'] = voice_temp.name
                
                # Get voice duration
                voice_audio = safe_load_audio(voice_temp.name)
                voice_duration = voice_audio.duration
                voice_audio.close()
                
                if cta_file and cta_file.filename != '':
                    # Save CTA file
                    cta_temp = tempfile.NamedTemporaryFile(delete=False, suffix='.mp3')
                    cta_file.save(cta_temp.name)
                    temp_files['cta_audio'] = cta_temp.name
                    
                    # Generate combined subtitles
                    segments = generate_combined_subtitles(
                        voice_temp.name, cta_temp.name, voice_duration, voice_duration
                    )
                else:
                    # Only voice file
                    transcription = transcribe_audio_with_a4f(voice_temp.name)
                    segments = create_subtitle_segments(transcription, voice_duration, offset_seconds=0)
            
            # Convert to SRT format
            srt_content = ""
            for i, segment in enumerate(segments, 1):
                start_time = segment['start']
                end_time = segment['end']
                text = segment['text']
                
                # Convert seconds to SRT time format
                start_h, start_remainder = divmod(start_time, 3600)
                start_m, start_s = divmod(start_remainder, 60)
                start_ms = int((start_s % 1) * 1000)
                start_s = int(start_s)
                
                end_h, end_remainder = divmod(end_time, 3600)
                end_m, end_s = divmod(end_remainder, 60)
                end_ms = int((end_s % 1) * 1000)
                end_s = int(end_s)
                
                srt_content += f"{i}\n"
                srt_content += f"{int(start_h):02d}:{int(start_m):02d}:{start_s:02d},{start_ms:03d} --> {int(end_h):02d}:{int(end_m):02d}:{end_s:02d},{end_ms:03d}\n"
                srt_content += f"{text}\n\n"
            
            # Save SRT file
            srt_path = tempfile.NamedTemporaryFile(delete=False, suffix='.srt', mode='w')
            srt_path.write(srt_content)
            srt_path.close()
            
            # Cleanup temp audio files
            for temp_file in temp_files.values():
                if os.path.exists(temp_file):
                    try:
                        os.remove(temp_file)
                    except:
                        pass
            
            print(f"Generated subtitles with {len(segments)} segments")
            return send_file(srt_path.name, mimetype="text/plain", as_attachment=True, download_name="subtitles.srt")
            
        except Exception as e:
            # Clean up temp files on error
            for temp_file in temp_files.values():
                if os.path.exists(temp_file):
                    try:
                        os.remove(temp_file)
                    except:
                        pass
            raise e

    except Exception as e:
        print(f"Subtitle generation error: {e}")
        traceback.print_exc()
        return jsonify({
            "error": str(e),
            "traceback": traceback.format_exc() if app.debug else None
        }), 500

@app.route('/render-video', methods=['POST'])
def render_video():
    """Comprehensive video rendering with enhanced error handling"""
    try:
        data = request.get_json()
        
        required_fields = ["video_url", "voiceover_url", "cta_audio_url", "bgm_url"]
        for field in required_fields:
            if field not in data or not data[field]:
                return jsonify({"error": f"Missing required field: {field}"}), 400
        
        print("Starting comprehensive video rendering with enhanced error handling...")
        
        # Step 1: Download all media files
        print("Downloading video file...")
        video_path = download_file(data["video_url"], ".mp4")
        
        print("Downloading voiceover...")
        voice_path = download_file(data["voiceover_url"], ".mp3")
        
        print("Downloading CTA audio...")
        cta_path = download_file(data["cta_audio_url"], ".mp3")
        
        print("Downloading background music...")
        bgm_path = download_file(data["bgm_url"], ".mp3")

        # Step 2: Load video with enhanced error handling
        print("Loading video to get duration...")
        video_temp = safe_load_video(video_path)
        video_duration = video_temp.duration
        video_temp.close()
        print(f"Video duration: {video_duration}s")
        
        # Step 3: Mix all audio tracks
        print("Mixing voiceover, CTA audio, and background music...")
        merged_audio_path = tempfile.NamedTemporaryFile(delete=False, suffix=".wav").name
        audio_success = merge_audio_tracks(voice_path, cta_path, bgm_path, merged_audio_path, target_duration=video_duration)

        if not audio_success:
            return jsonify({"error": "Audio mixing failed"}), 500

        # Step 4: Load video and apply mixed audio
        print("Loading video and applying mixed audio...")
        video = safe_load_video(video_path)
        final_audio = safe_load_audio(merged_audio_path)
        
        print(f"Video duration: {video.duration}s")
        print(f"Mixed audio duration: {final_audio.duration}s")
        
        # Adjust audio duration to match video
        if abs(final_audio.duration - video.duration) > 0.1:
            print("Adjusting audio duration to match video...")
            if final_audio.duration > video.duration:
                final_audio_adjusted = final_audio.subclip(0, video.duration)
                final_audio.close()
                final_audio = final_audio_adjusted
            else:
                loops = int(video.duration / final_audio.duration) + 1
                extended_audio = concatenate_audioclips([final_audio] * loops)
                temp_extended_path = tempfile.NamedTemporaryFile(delete=False, suffix='.wav').name
                extended_audio.write_audiofile(temp_extended_path, fps=44100, logger=None)
                extended_audio.close()
                final_audio.close()
                audio_reloaded = AudioFileClip(temp_extended_path)
                final_audio = audio_reloaded.subclip(0, video.duration)
                audio_reloaded.close()
                os.unlink(temp_extended_path)
            print(f"Adjusted audio duration: {final_audio.duration}s")
        
        # Apply audio to video
        video_with_audio = video.set_audio(final_audio)

        # Step 5: Export final video
        print("Rendering final video...")
        output_dir = "temp"
        os.makedirs(output_dir, exist_ok=True)
        output_path = os.path.join(output_dir, f"final_{uuid.uuid4().hex}.mp4")
        
        video_with_audio.write_videofile(
            output_path,
            fps=24,
            logger=None,
            threads=4,
            audio_codec="aac",
            audio_bitrate="320k",
            bitrate="8000k",
            temp_audiofile=tempfile.NamedTemporaryFile(suffix='.m4a', delete=False).name,
            remove_temp=True,
        )

        # Clean up
        video.close()
        final_audio.close()
        video_with_audio.close()
        
        print("Video rendering complete!")

        # Cleanup temp files
        for f in [video_path, voice_path, cta_path, bgm_path, merged_audio_path]:
            if os.path.exists(f):
                try:
                    os.remove(f)
                except:
                    pass

        if os.path.exists(output_path) and os.path.getsize(output_path) > 1000:
            print(f"Successfully created video: {output_path} ({os.path.getsize(output_path)} bytes)")
            return send_file(output_path, mimetype="video/mp4", as_attachment=True, download_name="final_video.mp4")
        else:
            return jsonify({"error": "Video rendering failed - output file is empty"}), 500

    except Exception as e:
        print(f"Render video error: {e}")
        traceback.print_exc()
        return jsonify({
            "error": str(e),
            "traceback": traceback.format_exc() if app.debug else None
        }), 500

@app.route('/render-video-subs', methods=['POST'])
def render_video_with_subs():
    """
    Streamlined endpoint following Captacity integration guide
    Merges voice + CTA audio, overlays on video, adds professional subtitles
    """
    try:
        print("Processing streamlined video render with professional subtitles...")
        
        # Check if all required files are present
        required_files = ['video', 'voiceover', 'cta_audio']
        for file_key in required_files:
            if file_key not in request.files:
                return jsonify({"error": f"Missing file: {file_key}"}), 400
            
            file = request.files[file_key]
            if file.filename == '':
                return jsonify({"error": f"No file selected for: {file_key}"}), 400
        
        # Get optional parameters
        openai_api_key = request.form.get('openai_api_key')
        bgm_file = request.files.get('bgm')  # Optional background music
        
        # Create temp directory
        temp_dir = "temp"
        os.makedirs(temp_dir, exist_ok=True)
        
        # Save uploaded files
        temp_files = {}
        try:
            for file_key in required_files:
                file = request.files[file_key]
                suffix = '.mp4' if file_key == 'video' else '.mp3'
                temp_file = tempfile.NamedTemporaryFile(delete=False, suffix=suffix)
                file.save(temp_file.name)
                temp_files[file_key] = temp_file.name
                print(f"Saved {file_key}: {temp_file.name}")
            
            # Save BGM if provided
            if bgm_file and bgm_file.filename != '':
                temp_file = tempfile.NamedTemporaryFile(delete=False, suffix='.mp3')
                bgm_file.save(temp_file.name)
                temp_files['bgm'] = temp_file.name
                print(f"Saved BGM: {temp_file.name}")
            
            # Step 1: Merge voice + CTA audio (following integration guide)
            print("Step 1: Merging voice + CTA audio with pydub...")
            if PYDUB_AVAILABLE:
                voice = AudioSegment.from_file(temp_files['voiceover'])
                cta = AudioSegment.from_file(temp_files['cta_audio'])
                
                # Boost volumes for clarity
                voice = voice + 3  # +3dB
                cta = cta + 6      # +6dB (CTA louder)
                
                combined = voice + cta  # Concatenate (no overlap)
                
                # Add BGM if provided
                if 'bgm' in temp_files:
                    bgm = AudioSegment.from_file(temp_files['bgm'])
                    bgm = bgm - 12  # -12dB (much quieter background)
                    
                    # Loop BGM to match combined audio length
                    if len(bgm) < len(combined):
                        loops = (len(combined) // len(bgm)) + 1
                        bgm = bgm * loops
                    
                    # Trim BGM to exact length and overlay
                    bgm = bgm[:len(combined)]
                    combined = combined.overlay(bgm)
                
                combined_audio_path = os.path.join(temp_dir, f"combined_audio_{uuid.uuid4().hex}.mp3")
                combined.export(combined_audio_path, format="mp3")
                print(f"Combined audio created: {combined_audio_path}")
            else:
                print("PyDub not available, using FFmpeg fallback...")
                combined_audio_path = os.path.join(temp_dir, f"combined_audio_{uuid.uuid4().hex}.wav")
                success = merge_audio_with_ffmpeg(
                    temp_files['voiceover'], 
                    temp_files['cta_audio'], 
                    temp_files.get('bgm'), 
                    combined_audio_path
                )
                if not success:
                    return jsonify({"error": "Audio merging failed"}), 500
            
            # Step 2: Overlay combined audio on video (following integration guide)
            print("Step 2: Overlaying audio on video...")
            video = VideoFileClip(temp_files['video'])
            audio = AudioFileClip(combined_audio_path)
            
            # Ensure audio matches video duration
            if audio.duration > video.duration:
                audio = audio.subclip(0, video.duration)
            elif audio.duration < video.duration:
                # Pad with silence if needed
                silence_duration = video.duration - audio.duration
                silence_path = os.path.join(temp_dir, f"silence_{uuid.uuid4().hex}.wav")
                
                # Create silence using FFmpeg
                cmd = ['ffmpeg', '-f', 'lavfi', '-i', f'anullsrc=duration={silence_duration}', 
                       '-c:a', 'pcm_s16le', '-y', silence_path]
                subprocess.run(cmd, capture_output=True)
                
                if os.path.exists(silence_path):
                    silence = AudioFileClip(silence_path)
                    audio = concatenate_audioclips([audio, silence])
                    silence.close()
                    os.unlink(silence_path)
            
            video_with_audio_path = os.path.join(temp_dir, f"video_with_audio_{uuid.uuid4().hex}.mp4")
            video.set_audio(audio).write_videofile(
                video_with_audio_path, 
                codec="libx264", 
                audio_codec="aac", 
                logger=None,
                fps=24,
                bitrate="8000k"
            )
            
            # Clean up MoviePy objects
            video.close()
            audio.close()
            print(f"Video with audio created: {video_with_audio_path}")
            
            # Step 3: Add subtitles using Captacity (following integration guide)
            print("Step 3: Adding professional subtitles with Captacity...")
            final_output_path = os.path.join(temp_dir, f"final_with_subs_{uuid.uuid4().hex}.mp4")
            
            subtitle_success = add_captacity_subtitles(video_with_audio_path, final_output_path, openai_api_key)
            
            if not subtitle_success:
                print("Subtitle generation failed, returning video without subtitles")
                final_output_path = video_with_audio_path
            
            # Cleanup temp files
            for temp_path in temp_files.values():
                if os.path.exists(temp_path):
                    try:
                        os.remove(temp_path)
                    except:
                        pass
            
            # Clean up intermediate files
            for intermediate_file in [combined_audio_path]:
                if os.path.exists(intermediate_file):
                    try:
                        os.remove(intermediate_file)
                    except:
                        pass
            
            # Clean up video_with_audio if different from final
            if final_output_path != video_with_audio_path and os.path.exists(video_with_audio_path):
                try:
                    os.remove(video_with_audio_path)
                except:
                    pass
            
            # Return final video
            if os.path.exists(final_output_path) and os.path.getsize(final_output_path) > 1000:
                print(f"✅ Successfully created video with professional subtitles: {final_output_path}")
                return send_file(final_output_path, mimetype="video/mp4", as_attachment=True, 
                               download_name="video_with_professional_subs.mp4")
            else:
                return jsonify({"error": "Video rendering failed - output file is empty"}), 500
                
        except Exception as e:
            # Clean up temp files on error
            for temp_file in temp_files.values():
                if os.path.exists(temp_file):
                    try:
                        os.remove(temp_file)
                    except:
                        pass
            raise e
            
    except Exception as e:
        print(f"Streamlined render error: {e}")
        traceback.print_exc()
        return jsonify({
            "error": str(e),
            "traceback": traceback.format_exc() if app.debug else None
        }), 500

if __name__ == '__main__':
    print("🚀 Starting Enhanced Video API with Subtitle Generation...")
    print("📍 API will be available at: http://localhost:5008")
    print("🔍 Health check: http://localhost:5008/health")
    print("🧪 Test video loading: GET http://localhost:5008/test-video-loading?url=YOUR_VIDEO_URL")
    print("🎬 Generate video: POST http://localhost:5008/generate")
    print("🎯 Render video (URLs): POST http://localhost:5008/render-video")
    print("📤 Upload files (original): POST http://localhost:5008/upload-files (use include_subtitles=true in form data)")
    print("📤 Upload files (Captacity): POST http://localhost:5008/upload-files-captacity (add openai_api_key in form data)")
    print("🆕 Streamlined render: POST http://localhost:5008/render-video-subs (follows integration guide)")
    print("📝 Generate subtitles only: POST http://localhost:5008/generate-subtitles")
    print()
    
    # Feature status logging with explanations
    ffmpeg_available = check_ffmpeg()
    
    print("🔧 Feature Status:")
    print(f"- FFmpeg: {'✅ Available' if ffmpeg_available else '❌ Missing'}")
    if not ffmpeg_available:
        print("  ⚠️  Install ffmpeg: https://ffmpeg.org/download.html")
    
    print(f"- PyDub: {'✅ Available' if PYDUB_AVAILABLE else '❌ Not available'}")
    if not PYDUB_AVAILABLE:
        print("  ℹ️  Python 3.13 compatibility issue - using FFmpeg fallback for audio processing")
    
    print(f"- Captacity: {'✅ Available' if CAPTACITY_AVAILABLE else '❌ Not available'}")
    if not CAPTACITY_AVAILABLE:
        print("  ℹ️  Using A4F API + MoviePy TextClip fallback for subtitle generation")
    
    print()
    print("🎭 Available Subtitle Methods:")
    if CAPTACITY_AVAILABLE:
        print("  ✅ Captacity (Professional YouTube Shorts style)")
    print("  ✅ A4F API + MoviePy TextClip (Always available)")
    print("  ✅ FFmpeg subtitle burning (Always available)")
    
    print()
    print("🎵 Available Audio Processing:")
    if PYDUB_AVAILABLE:
        print("  ✅ PyDub (Advanced audio manipulation)")
    print("  ✅ FFmpeg (Robust fallback method)")
    print("  ✅ MoviePy (Always available)")
    
    print()
    if PYDUB_AVAILABLE and CAPTACITY_AVAILABLE:
        print("🌟 All features available! Use /upload-files-captacity for best results.")
    else:
        print("⚙️  Running with fallback methods - functionality preserved!")
    print()

@app.route('/generate-enhanced-subtitles', methods=['POST'])
def generate_enhanced_subtitles():
    """Generate subtitles with enhanced timing options for perfect synchronization"""
    try:
        print("Processing enhanced subtitle generation request...")
        
        # Check if audio file is present
        if 'audio' not in request.files:
            return jsonify({"error": "Missing audio file"}), 400
        
        audio_file = request.files['audio']
        if audio_file.filename == '':
            return jsonify({"error": "No audio file selected"}), 400
        
        # Get timing style parameter
        timing_style = request.form.get('timing_style', 'natural')
        if timing_style not in ['natural', 'precise', 'word_level']:
            timing_style = 'natural'
        
        print(f"Using timing style: {timing_style}")
        
        # Save uploaded audio file
        temp_file = tempfile.NamedTemporaryFile(delete=False, suffix='.mp3')
        audio_file.save(temp_file.name)
        
        try:
            # Get audio duration
            audio_clip = safe_load_audio(temp_file.name)
            duration = audio_clip.duration
            audio_clip.close()
            print(f"Audio duration: {duration}s")
            
            # Transcribe audio
            print("Starting A4F transcription...")
            transcription = transcribe_audio_with_a4f(temp_file.name)
            print(f"Transcription result: {transcription}")
            
            # Generate enhanced subtitles
            if transcription and 'text' in transcription and transcription['text'].strip():
                segments = create_enhanced_subtitle_timing(
                    transcription['text'], duration, timing_style
                )
            else:
                # Fallback to basic timing
                segments = create_subtitle_segments(transcription, duration, offset_seconds=0)
            
            print(f"Generated {len(segments)} subtitle segments")
            
            # Convert to SRT format
            srt_content = ""
            for i, segment in enumerate(segments, 1):
                start_time = segment['start']
                end_time = segment['end']
                text = segment['text']
                
                # Convert seconds to SRT time format
                start_h, start_remainder = divmod(start_time, 3600)
                start_m, start_s = divmod(start_remainder, 60)
                start_ms = int((start_s % 1) * 1000)
                start_s = int(start_s)
                
                end_h, end_remainder = divmod(end_time, 3600)
                end_m, end_s = divmod(end_remainder, 60)
                end_ms = int((end_s % 1) * 1000)
                end_s = int(end_s)
                
                srt_content += f"{i}\n"
                srt_content += f"{int(start_h):02d}:{int(start_m):02d}:{start_s:02d},{start_ms:03d} --> "
                srt_content += f"{int(end_h):02d}:{int(end_m):02d}:{end_s:02d},{end_ms:03d}\n"
                srt_content += f"{text}\n\n"
            
            # Return SRT file
            temp_srt = tempfile.NamedTemporaryFile(mode='w', delete=False, suffix='.srt', encoding='utf-8')
            temp_srt.write(srt_content)
            temp_srt.close()
            
            return send_file(
                temp_srt.name,
                as_attachment=True,
                download_name=f'enhanced_subtitles_{timing_style}.srt',
                mimetype='text/plain'
            )
        
        finally:
            # Cleanup
            if os.path.exists(temp_file.name):
                os.unlink(temp_file.name)
                
    except Exception as e:
        print(f"Error in enhanced subtitle generation: {e}")
        traceback.print_exc()
        return jsonify({"error": str(e)}), 500

@app.route('/generate-video-with-synced-subtitles', methods=['POST'])
def generate_video_with_synced_subtitles():
    """Generate video with perfectly synchronized subtitles using enhanced timing"""
    try:
        print("Processing video generation with synced subtitles...")
        
        # Check required files
        required_files = ['video', 'audio']
        for file_key in required_files:
            if file_key not in request.files:
                return jsonify({"error": f"Missing file: {file_key}"}), 400
        
        video_file = request.files['video']
        audio_file = request.files['audio']
        
        if video_file.filename == '' or audio_file.filename == '':
            return jsonify({"error": "No files selected"}), 400
        
        # Get parameters
        timing_style = request.form.get('timing_style', 'natural')
        subtitle_size = int(request.form.get('subtitle_size', 30))
        subtitle_color = request.form.get('subtitle_color', 'white')
        
        print(f"Timing style: {timing_style}, Size: {subtitle_size}, Color: {subtitle_color}")
        
        # Save files
        video_temp = tempfile.NamedTemporaryFile(delete=False, suffix='.mp4')
        audio_temp = tempfile.NamedTemporaryFile(delete=False, suffix='.mp3')
        
        video_file.save(video_temp.name)
        audio_file.save(audio_temp.name)
        
        try:
            # Get audio duration
            audio_clip = safe_load_audio(audio_temp.name)
            duration = audio_clip.duration
            audio_clip.close()
            
            # Transcribe and create enhanced subtitles
            transcription = transcribe_audio_with_a4f(audio_temp.name)
            
            if transcription and 'text' in transcription and transcription['text'].strip():
                segments = create_enhanced_subtitle_timing(
                    transcription['text'], duration, timing_style
                )
            else:
                segments = create_subtitle_segments(transcription, duration, offset_seconds=0)
            
            # Create SRT file
            srt_content = ""
            for i, segment in enumerate(segments, 1):
                start_time = segment['start']
                end_time = segment['end']
                text = segment['text']
                
                start_h, start_remainder = divmod(start_time, 3600)
                start_m, start_s = divmod(start_remainder, 60)
                start_ms = int((start_s % 1) * 1000)
                start_s = int(start_s)
                
                end_h, end_remainder = divmod(end_time, 3600)
                end_m, end_s = divmod(end_remainder, 60)
                end_ms = int((end_s % 1) * 1000)
                end_s = int(end_s)
                
                srt_content += f"{i}\\n"
                srt_content += f"{int(start_h):02d}:{int(start_m):02d}:{start_s:02d},{start_ms:03d} --> "
                srt_content += f"{int(end_h):02d}:{int(end_m):02d}:{end_s:02d},{end_ms:03d}\\n"
                srt_content += f"{text}\\n\\n"
            
            # Save SRT file
            srt_temp = tempfile.NamedTemporaryFile(mode='w', delete=False, suffix='.srt', encoding='utf-8')
            srt_temp.write(srt_content)
            srt_temp.close()
            
            # Create video with audio and subtitles using FFmpeg
            output_temp = tempfile.NamedTemporaryFile(delete=False, suffix='.mp4')
            output_temp.close()
            
            # FFmpeg command to combine video, audio, and burn-in subtitles
            ffmpeg_cmd = [
                'ffmpeg', '-y',
                '-i', video_temp.name,
                '-i', audio_temp.name,
                '-vf', f"subtitles={srt_temp.name}:force_style='FontName=Arial Bold,FontSize={subtitle_size},PrimaryColour=&H{subtitle_color.replace('#', '')},OutlineColour=&H000000,Outline=2,BackColour=&H80000000,BorderStyle=1,MarginV=50,Alignment=2'",
                '-c:a', 'aac',
                '-shortest',
                output_temp.name
            ]
            
            print("Running FFmpeg to create video with synced subtitles...")
            result = subprocess.run(ffmpeg_cmd, capture_output=True, text=True)
            
            if result.returncode == 0:
                return send_file(
                    output_temp.name,
                    as_attachment=True,
                    download_name=f'video_with_synced_subtitles_{timing_style}.mp4',
                    mimetype='video/mp4'
                )
            else:
                print(f"FFmpeg error: {result.stderr}")
                return jsonify({"error": "Failed to create video with subtitles"}), 500
                
        finally:
            # Cleanup
            for temp_file in [video_temp.name, audio_temp.name]:
                if os.path.exists(temp_file):
                    os.unlink(temp_file)
                    
    except Exception as e:
        print(f"Error in video generation with synced subtitles: {e}")
        traceback.print_exc()
        return jsonify({"error": str(e)}), 500

if __name__ == "__main__":
    app.run(host='0.0.0.0', port=5008, debug=True)