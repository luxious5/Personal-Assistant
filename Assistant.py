import json
import os
import re
import time
import threading
from datetime import datetime, timedelta
from threading import Timer
import speech_recognition as sr
from gtts import gTTS
import tempfile
import platform


# Try to import playsound for audio playback
try:
    from playsound import playsound
    HAS_PLAYSOUND = True
except ImportError:
    HAS_PLAYSOUND = False

# Try pygame as fallback
try:
    import pygame
    HAS_PYGAME = True
    pygame.mixer.init()
except ImportError:
    HAS_PYGAME = False


class VoiceAssistant:
    def __init__(self, data_file="schedule.json"):
        self.data_file = data_file
        self.schedules = []
        self.active_timers = {}
        self.recognizer = sr.Recognizer()
        self.microphone = sr.Microphone()
        self.speaking = False
        self.listening = False
        
        # Calibrate microphone for ambient noise
        print("🎤 Calibrating microphone... please wait")
        with self.microphone as source:
            self.recognizer.adjust_for_ambient_noise(source, duration=2)
        print("✅ Microphone ready!")
        
        self.load_schedules()
        self._restore_timers()
    
    def speak(self, text):
        """Convert text to speech and play it."""
        print(f"🤖 Assistant: {text}")
        
        try:
            # Create temporary audio file
            tts = gTTS(text=text, lang='en', slow=False)
            with tempfile.NamedTemporaryFile(delete=False, suffix='.mp3') as fp:
                temp_path = fp.name
                tts.save(temp_path)
            
            # Play audio
            if HAS_PLAYSOUND:
                playsound(temp_path)
            elif HAS_PYGAME:
                pygame.mixer.music.load(temp_path)
                pygame.mixer.music.play()
                while pygame.mixer.music.get_busy():
                    time.sleep(0.1)
            else:
                # Fallback: just print if no audio player available
                pass
            
            # Clean up temp file
            try:
                os.remove(temp_path)
            except:
                pass
                
        except Exception as e:
            print(f"[Audio error: {e}]")
    
    def listen(self, timeout=5, phrase_time_limit=10):
        """Listen to voice input and convert to text."""
        print("🎤 Listening... (speak now)")
        self.listening = True
        
        try:
            with self.microphone as source:
                # Brief pause to let microphone settle
                time.sleep(0.5)
                audio = self.recognizer.listen(source, timeout=timeout, 
                                               phrase_time_limit=phrase_time_limit)
            
            print("🔄 Processing speech...")
            text = self.recognizer.recognize_google(audio)
            print(f"👤 You said: {text}")
            self.listening = False
            return text
            
        except sr.WaitTimeoutError:
            print("⏱️ Listening timed out - no speech detected")
            self.listening = False
            return None
        except sr.UnknownValueError:
            print("❌ Could not understand audio")
            self.listening = False
            return None
        except sr.RequestError as e:
            print(f"❌ Speech recognition error: {e}")
            self.listening = False
            return None
    
    def load_schedules(self):
        """Load existing schedules from file."""
        if os.path.exists(self.data_file):
            try:
                with open(self.data_file, 'r') as f:
                    self.schedules = json.load(f)
                self.schedules = [s for s in self.schedules 
                                if datetime.fromisoformat(s['time']) > datetime.now()]
                self.save_schedules()
            except Exception as e:
                print(f"Error loading schedules: {e}")
                self.schedules = []
        else:
            self.schedules = []
    
    def save_schedules(self):
        """Save schedules to file."""
        with open(self.data_file, 'w') as f:
            json.dump(self.schedules, f, indent=2)
    
    def parse_time(self, time_input):
        """Parse various time input formats."""
        time_input = time_input.lower().strip()
        
        # Handle spoken time formats
        time_input = time_input.replace(" a.m.", " AM").replace(" p.m.", " PM")
        time_input = time_input.replace(" am", " AM").replace(" pm", " PM")
        
        # Convert spoken numbers to digits for relative time
        number_words = {
            'one': '1', 'two': '2', 'three': '3', 'four': '4', 'five': '5',
            'six': '6', 'seven': '7', 'eight': '8', 'nine': '9', 'ten': '10',
            'eleven': '11', 'twelve': '12', 'fifteen': '15', 'twenty': '20',
            'thirty': '30', 'forty': '40', 'fifty': '50', 'sixty': '60'
        }
        
        for word, num in number_words.items():
            time_input = time_input.replace(f" {word} ", f" {num} ")
            time_input = time_input.replace(f" {word}", f" {num}")
        
        formats = [
            "%Y-%m-%d %H:%M",
            "%d-%m-%Y %H:%M",
            "%m/%d/%Y %H:%M",
            "%I:%M %p",  # 12-hour format with AM/PM
            "%H:%M",     # 24-hour format
            "%Y-%m-%d %H:%M:%S",
        ]
        
        for fmt in formats:
            try:
                dt = datetime.strptime(time_input, fmt)
                if fmt == "%H:%M" or fmt == "%I:%M %p":
                    now = datetime.now()
                    dt = dt.replace(year=now.year, month=now.month, day=now.day)
                    if dt < now:
                        dt += timedelta(days=1)
                return dt
            except ValueError:
                continue
        
        # Relative time patterns
        relative_patterns = [
            (r'in (\d+) minute(s?)', 'minutes'),
            (r'in (\d+) hour(s?)', 'hours'),
            (r'in (\d+) day(s?)', 'days'),
            (r'after (\d+) minute(s?)', 'minutes'),
            (r'after (\d+) hour(s?)', 'hours'),
        ]
        
        for pattern, unit in relative_patterns:
            match = re.search(pattern, time_input)
            if match:
                value = int(match.group(1))
                now = datetime.now()
                if unit == 'minutes':
                    return now + timedelta(minutes=value)
                elif unit == 'hours':
                    return now + timedelta(hours=value)
                elif unit == 'days':
                    return now + timedelta(days=value)
        
        # Handle "at [time]" format
        at_match = re.search(r'at (\d{1,2}):?(\d{2})?\s*(am|pm)?', time_input)
        if at_match:
            hour = int(at_match.group(1))
            minute = int(at_match.group(2)) if at_match.group(2) else 0
            period = at_match.group(3)
            
            if period == 'pm' and hour != 12:
                hour += 12
            elif period == 'am' and hour == 12:
                hour = 0
            
            now = datetime.now()
            dt = now.replace(hour=hour, minute=minute, second=0, microsecond=0)
            if dt < now:
                dt += timedelta(days=1)
            return dt
        
        # Handle "tomorrow at [time]"
        tomorrow_match = re.search(r'tomorrow at (\d{1,2}):?(\d{2})?\s*(am|pm)?', time_input)
        if tomorrow_match:
            hour = int(tomorrow_match.group(1))
            minute = int(tomorrow_match.group(2)) if tomorrow_match.group(2) else 0
            period = tomorrow_match.group(3)
            
            if period == 'pm' and hour != 12:
                hour += 12
            elif period == 'am' and hour == 12:
                hour = 0
            
            tomorrow = datetime.now() + timedelta(days=1)
            dt = tomorrow.replace(hour=hour, minute=minute, second=0, microsecond=0)
            return dt
        
        raise ValueError(f"Could not parse time: {time_input}")
    
    def add_schedule(self, title, time_input, description=""):
        """Add a new schedule entry."""
        try:
            event_time = self.parse_time(time_input)
            
            if event_time < datetime.now():
                self.speak("I cannot schedule events in the past. Please provide a future time.")
                return False
            
            event = {
                'id': len(self.schedules) + 1,
                'title': title,
                'time': event_time.isoformat(),
                'description': description,
                'notified': False
            }
            
            self.schedules.append(event)
            self.save_schedules()
            self._set_reminder(event)
            
            time_str = event_time.strftime('%I:%M %p' if event_time.hour <= 12 else '%H:%M')
            date_str = event_time.strftime('%B %d, %Y') if event_time.date() != datetime.now().date() else 'today'
            
            self.speak(f"Done! I've scheduled {title} for {date_str} at {time_str}")
            return True
            
        except ValueError as e:
            self.speak("I didn't understand that time. Try saying something like 'in 30 minutes', 'at 3 PM', or 'tomorrow at 9 AM'")
            return False
    
    def _set_reminder(self, event):
        """Set a timer for the reminder."""
        event_time = datetime.fromisoformat(event['time'])
        delay = (event_time - datetime.now()).total_seconds()
        
        if delay <= 0:
            return
        
        def reminder_callback():
            self._notify(event)
        
        timer = Timer(delay, reminder_callback)
        timer.daemon = True
        timer.start()
        self.active_timers[event['id']] = timer
    
    def _notify(self, event):
        """Display and speak notification when time is reached."""
        title = event['title']
        desc = event['description']
        
        message = f"Reminder! It's time for {title}"
        if desc:
            message += f". {desc}"
        
        print("\n" + "="*50)
        print(f"🔔 {message}")
        print("="*50 + "\n")
        
        self.speak(message)
        
        # Mark as notified
        for s in self.schedules:
            if s['id'] == event['id']:
                s['notified'] = True
                break
        self.save_schedules()
    
    def list_schedules(self):
        """Display and speak all upcoming schedules."""
        if not self.schedules:
            self.speak("You have no upcoming schedules.")
            return
        
        self.speak("Here are your upcoming schedules:")
        print("\n📅 Your Upcoming Schedules:")
        print("-" * 50)
        
        now = datetime.now()
        for event in sorted(self.schedules, key=lambda x: x['time']):
            event_time = datetime.fromisoformat(event['time'])
            time_diff = event_time - now
            
            if time_diff.total_seconds() > 0:
                days = time_diff.days
                hours, remainder = divmod(time_diff.seconds, 3600)
                minutes, _ = divmod(remainder, 60)
                
                time_str = ""
                if days > 0:
                    time_str += f"{days} day{'s' if days > 1 else ''} "
                if hours > 0:
                    time_str += f"{hours} hour{'s' if hours > 1 else ''} "
                time_str += f"{minutes} minute{'s' if minutes != 1 else ''}"
                
                status = "✅" if event['notified'] else "⏳"
                display_time = event_time.strftime('%I:%M %p %B %d')
                
                print(f"{status} [{event['id']}] {event['title']}")
                print(f"   📍 {display_time} (in {time_str})")
                if event['description']:
                    print(f"   📝 {event['description']}")
                print()
                
                # Speak summary for first 3 events
                if event['id'] <= 3:
                    self.speak(f"{event['title']} in {time_str}")
    
    def delete_schedule(self, schedule_id):
        """Remove a schedule by ID."""
        original_len = len(self.schedules)
        self.schedules = [s for s in self.schedules if s['id'] != schedule_id]
        
        if len(self.schedules) < original_len:
            if schedule_id in self.active_timers:
                self.active_timers[schedule_id].cancel()
                del self.active_timers[schedule_id]
            
            self.save_schedules()
            self.speak(f"Schedule {schedule_id} has been deleted.")
            return True
        else:
            self.speak(f"I couldn't find schedule {schedule_id}.")
            return False
    
    def clear_all(self):
        """Clear all schedules."""
        for timer in self.active_timers.values():
            timer.cancel()
        self.active_timers.clear()
        self.schedules = []
        self.save_schedules()
        self.speak("All schedules have been cleared.")
    
    def _restore_timers(self):
        """Restore timers for existing schedules on startup."""
        for event in self.schedules:
            if not event['notified']:
                self._set_reminder(event)
    
    def process_voice_command(self, command):
        """Process voice commands."""
        command = command.lower().strip()
        
        # Add schedule patterns
        add_patterns = [
            r'(?:add|create|schedule|set) (?:a )?(?:reminder|event|schedule|task|meeting) (?:for )?(?:called )?(.+?) (?:at|for|in|on) (.+)',
            r'remind me (?:to )?(.+?) (?:at|in|on) (.+)',
            r'schedule (.+?) (?:at|for|in|on) (.+)',
        ]
        
        for pattern in add_patterns:
            match = re.search(pattern, command)
            if match:
                title = match.group(1).strip()
                time_str = match.group(2).strip()
                self.add_schedule(title, time_str)
                return
        
        # List schedules
        if any(word in command for word in ['list', 'show', 'what do i have', 'my schedules', 'upcoming']):
            self.list_schedules()
            return
        
        # Delete schedule
        delete_match = re.search(r'(?:delete|remove|cancel) (?:schedule )?(?:number )?(\d+)', command)
        if delete_match:
            self.delete_schedule(int(delete_match.group(1)))
            return
        
        # Clear all
        if any(phrase in command for phrase in ['clear all', 'delete all', 'remove all']):
            self.speak("Are you sure you want to delete all schedules? Say yes or no.")
            response = self.listen(timeout=5)
            if response and 'yes' in response.lower():
                self.clear_all()
            else:
                self.speak("Cancelled. Your schedules are safe.")
            return
        
        # Help
        if any(word in command for word in ['help', 'what can you do', 'commands']):
            self.speak("I can help you manage your schedule. Say things like: 'Add meeting at 3 PM', 'Remind me to call mom in 30 minutes', 'What are my schedules', or 'Delete schedule 1'")
            return
        
        # Time check
        if any(phrase in command for phrase in ['what time is it', 'current time', 'time now']):
            now = datetime.now()
            self.speak(f"It's {now.strftime('%I:%M %p')}")
            return
        
        # Greetings
        if any(word in command for word in ['hello', 'hi', 'hey']):
            self.speak("Hello! I'm your schedule assistant. How can I help you today?")
            return
        
        # Goodbye
        if any(word in command for word in ['goodbye', 'bye', 'see you', 'exit', 'quit']):
            self.speak("Goodbye! I'll keep watching your schedules.")
            return "EXIT"
        
        self.speak("I'm not sure I understood. Try saying 'help' for examples of what I can do.")
    
    def run_voice_mode(self):
        """Run in continuous voice interaction mode."""
        self.speak("Voice mode activated. I'm listening. Say 'help' for commands or 'goodbye' to exit.")
        
        while True:
            try:
                command = self.listen(timeout=10, phrase_time_limit=15)
                
                if command is None:
                    continue
                
                result = self.process_voice_command(command)
                if result == "EXIT":
                    break
                    
            except KeyboardInterrupt:
                self.speak("Goodbye!")
                break
            except Exception as e:
                print(f"Error: {e}")
                self.speak("Something went wrong. Please try again.")
    
    def run_text_mode(self):
        """Run in text-based mode."""
        print("\n🤖 Welcome to your Voice-Enabled Schedule Assistant!")
        print("=" * 60)
        print("Commands:")
        print("  voice     - Switch to voice mode")
        print("  add       - Add schedule (text)")
        print("  list      - Show all schedules")
        print("  delete    - Remove schedule")
        print("  clear     - Remove all schedules")
        print("  help      - Show help")
        print("  quit      - Exit")
        print("=" * 60)
        
        while True:
            try:
                user_input = input("\n> ").strip().lower()
                
                if not user_input:
                    continue
                
                if user_input == 'voice':
                    self.run_voice_mode()
                    continue
                
                if user_input == 'quit' or user_input == 'exit':
                    self.speak("Goodbye! Your schedules are saved.")
                    break
                
                if user_input == 'help':
                    print("\nText Commands:")
                    print("  add 'Meeting' 'in 30 minutes'")
                    print("  add 'Doctor' '2026-06-29 09:00' 'Annual checkup'")
                    print("  add 'Lunch' '14:30'")
                    print("  list")
                    print("  delete 1")
                    print("  clear")
                    print("  voice  - Switch to voice mode")
                    continue
                
                if user_input == 'list':
                    self.list_schedules()
                    continue
                
                if user_input.startswith('add '):
                    # Parse: add "title" "time" "description"
                    import shlex
                    try:
                        args = shlex.split(user_input[4:])
                    except ValueError:
                        args = user_input[4:].split()
                    
                    if len(args) < 2:
                        print("❌ Usage: add <title> <time> [description]")
                        continue
                    
                    self.add_schedule(args[0], args[1], args[2] if len(args) > 2 else "")
                    continue
                
                if user_input.startswith('delete '):
                    try:
                        sid = int(user_input.split()[1])
                        self.delete_schedule(sid)
                    except (ValueError, IndexError):
                        print("❌ Usage: delete <id>")
                    continue
                
                if user_input == 'clear':
                    confirm = input("Are you sure? (yes/no): ").lower()
                    if confirm == 'yes':
                        self.clear_all()
                    continue
                
                print("❌ Unknown command. Type 'help' for available commands.")
                
            except KeyboardInterrupt:
                print("\n👋 Goodbye!")
                break


def main():
    # Check dependencies
    try:
        import speech_recognition
        import gtts
    except ImportError:
        print("❌ Missing dependencies!")
        print("Please install required packages:")
        print("  pip install SpeechRecognition gtts playsound")
        print("  pip install PyAudio  # For microphone input")
        print("\nOn Ubuntu/Debian, you may need:")
        print("  sudo apt-get install portaudio19-dev")
        return
    
    assistant = VoiceAssistant()
    assistant.run_text_mode()


if __name__ == "__main__":
    main()
