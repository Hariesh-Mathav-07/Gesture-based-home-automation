# Gesture Based Home Automation

## Project Description
This project helps physically disabled and elderly people control home appliances using hand gestures and eye blinks.

## Technologies Used
- Python
- OpenCV
- MediaPipe
- NumPy
- Arduino
- Twilio

## Features
- Hand Gesture Recognition
- Eye Blink Detection
- Bulb Control
- Motor Control
- Emergency Detection
- Emergency SMS Notification

## Hardware Requirements
- Arduino
- Webcam
- Relay Module
- Bulb
- DC Motor

## Installation

Install the required libraries:

```bash
pip install -r requirements.txt
```

## Run the Project

```bash
python new.py
```

## Working
The webcam detects hand gestures and eye blinks. Based on the detected gestures, Arduino controls the connected appliances. Rapid blinking triggers an emergency SMS notification through Twilio.

## Purpose
To provide an accessible and user-friendly home automation system.