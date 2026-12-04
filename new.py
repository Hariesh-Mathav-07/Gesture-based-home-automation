
import time
import os
import cv2
import mediapipe as mp
import numpy as np
import serial

# ---------- SERIAL ----------
SERIAL_PORT = "COM11"
BAUDRATE = 9600

arduino = serial.Serial(SERIAL_PORT, BAUDRATE, timeout=1)
time.sleep(2)

# ---------- TWILIO ALERT ----------
TWILIO_ACCOUNT_SID = os.getenv("TWILIO_ACCOUNT_SID")
TWILIO_AUTH_TOKEN = os.getenv("TWILIO_AUTH_TOKEN")
TWILIO_FROM_NUMBER = os.getenv("TWILIO_FROM_NUMBER")
EMERGENCY_TO_NUMBER = os.getenv("EMERGENCY_TO_NUMBER")

EMERGENCY_MESSAGE = "EMERGENCY: Rapid blink detected. Please check immediately."


def send_emergency_alert_via_twilio(message_text: str) -> bool:
    if not all([
        TWILIO_ACCOUNT_SID,
        TWILIO_AUTH_TOKEN,
        TWILIO_FROM_NUMBER,
        EMERGENCY_TO_NUMBER
    ]):
        print("[TWILIO] Missing environment variables.")
        return False

    try:
        from twilio.rest import Client

        client = Client(TWILIO_ACCOUNT_SID, TWILIO_AUTH_TOKEN)

        msg = client.messages.create(
            body=message_text,
            from_=TWILIO_FROM_NUMBER,
            to=EMERGENCY_TO_NUMBER
        )

        print(f"[TWILIO] SMS sent. SID={msg.sid}")
        return True

    except Exception as e:
        print("[TWILIO] Error sending SMS:", e)
        return False


def send_emergency_alert():
    return send_emergency_alert_via_twilio(EMERGENCY_MESSAGE)


# ---------- MEDIAPIPE ----------
mp_hands = mp.solutions.hands
mp_face = mp.solutions.face_mesh
mp_draw = mp.solutions.drawing_utils

hands = mp_hands.Hands(
    max_num_hands=1,
    min_detection_confidence=0.7,
    min_tracking_confidence=0.7
)

face_mesh = mp_face.FaceMesh(refine_landmarks=True)


# ---------- STATE ----------
bulb_status = False
motor_status = False
last_device = None

stable_fingers = None
stable_count = 0
GESTURE_STABLE_FRAMES = 7
gesture_locked = False

last_blink_time = 0
BLINK_COOLDOWN = 1.0

eye_closed = False

# Rapid blink emergency detection
EMERGENCY_BLINK_COUNT = 3
EMERGENCY_TIME_WINDOW = 2.0

blink_timestamps = []
emergency_triggered = False
emergency_message_time = 0


# ---------- EYE INDICES ----------
LEFT_EYE = [159, 145, 133, 33]
RIGHT_EYE = [386, 374, 362, 263]


# ---------- FUNCTIONS ----------
def send(cmd):
    arduino.write((cmd + "\n").encode())
    print("Sent:", cmd)


def count_fingers(lm):
    fingers = 0

    if lm[4][0] > lm[3][0]:
        fingers += 1

    for tip in [8, 12, 16, 20]:
        if lm[tip][1] < lm[tip - 2][1]:
            fingers += 1

    return fingers


def eye_aspect_ratio(pts, idx):
    return (
        np.linalg.norm(
            np.array(pts[idx[0]]) - np.array(pts[idx[1]])
        ) /
        np.linalg.norm(
            np.array(pts[idx[2]]) - np.array(pts[idx[3]])
        )
    )


def is_face_frontal(pts, w):
    le = np.mean([pts[i] for i in LEFT_EYE], axis=0)
    re = np.mean([pts[i] for i in RIGHT_EYE], axis=0)

    cx = (le[0] + re[0]) / 2

    return abs(cx - w / 2) / w < 0.08


# ---------- CAMERA ----------
cap = cv2.VideoCapture(0)

while True:

    ret, frame = cap.read()

    if not ret:
        break

    h, w, _ = frame.shape

    rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)

    hand_res = hands.process(rgb)
    face_res = face_mesh.process(rgb)

    now = time.time()

    # ---------- HAND GESTURE CONTROL ----------
    if hand_res.multi_hand_landmarks:

        hand = hand_res.multi_hand_landmarks[0]

        mp_draw.draw_landmarks(
            frame,
            hand,
            mp_hands.HAND_CONNECTIONS
        )

        lm = [
            (int(p.x * w), int(p.y * h))
            for p in hand.landmark
        ]

        fingers = count_fingers(lm)

        cv2.putText(
            frame,
            f"Fingers: {fingers}",
            (10, 100),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.8,
            (255, 255, 0),
            2
        )

        # Stable gesture logic
        if fingers == stable_fingers:
            stable_count += 1

        else:
            stable_fingers = fingers
            stable_count = 1
            gesture_locked = False

        if stable_count >= GESTURE_STABLE_FRAMES and not gesture_locked:

            gesture_locked = True

            if fingers == 2:

                bulb_status = not bulb_status

                send("B1" if bulb_status else "B0")

                last_device = "BULB"

            elif fingers == 5:

                motor_status = not motor_status

                send("M1" if motor_status else "M0")

                last_device = "MOTOR"

            elif fingers == 0 and last_device:

                if last_device == "BULB":

                    bulb_status = not bulb_status

                    send("B1" if bulb_status else "B0")

                elif last_device == "MOTOR":

                    motor_status = not motor_status

                    send("M1" if motor_status else "M0")

    else:

        stable_fingers = None
        stable_count = 0
        gesture_locked = False

    # ---------- EYE BLINK CONTROL ----------
    if face_res.multi_face_landmarks:

        face = face_res.multi_face_landmarks[0]

        pts = [
            (int(p.x * w), int(p.y * h))
            for p in face.landmark
        ]

        frontal = is_face_frontal(pts, w)

        cv2.putText(
            frame,
            f"Frontal: {'YES' if frontal else 'NO'}",
            (10, 160),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.8,
            (0, 255, 0) if frontal else (0, 0, 255),
            2
        )

        if frontal:

            ear = (
                eye_aspect_ratio(pts, LEFT_EYE) +
                eye_aspect_ratio(pts, RIGHT_EYE)
            ) / 2

            # Eye state transition
            if ear < 0.22 and not eye_closed:

                eye_closed = True

            elif ear >= 0.22 and eye_closed:

                # Eye just opened: one blink completed
                eye_closed = False

                # Normal blink toggle
                if (now - last_blink_time) > BLINK_COOLDOWN:

                    bulb_status = not bulb_status

                    send("B1" if bulb_status else "B0")

                    last_device = "BULB"

                    last_blink_time = now

                # Rapid blink emergency detection
                blink_timestamps.append(now)

                blink_timestamps = [
                    t for t in blink_timestamps
                    if now - t <= EMERGENCY_TIME_WINDOW
                ]

                if len(blink_timestamps) >= EMERGENCY_BLINK_COUNT:

                    if (
                        not emergency_triggered or
                        (now - emergency_message_time) > 5.0
                    ):

                        print("EMERGENCY DETECTED!")

                        emergency_triggered = True
                        emergency_message_time = now

                        blink_timestamps = []

                        try:

                            sent = send_emergency_alert()

                            if sent:
                                print("[ALERT] Emergency SMS SENT via Twilio.")

                            else:
                                print("[ALERT] Emergency SMS FAILED.")

                        except Exception as e:

                            print("[ALERT] Exception:", e)

    # ---------- DISPLAY ----------
    cv2.putText(
        frame,
        f"Bulb: {'ON' if bulb_status else 'OFF'}",
        (10, 30),
        cv2.FONT_HERSHEY_SIMPLEX,
        0.9,
        (0, 255, 0),
        2
    )

    cv2.putText(
        frame,
        f"Motor: {'ON' if motor_status else 'OFF'}",
        (10, 65),
        cv2.FONT_HERSHEY_SIMPLEX,
        0.9,
        (255, 0, 0),
        2
    )

    if emergency_triggered and (now - emergency_message_time) < 3.0:

        cv2.putText(
            frame,
            "EMERGENCY!",
            (10, h - 60),
            cv2.FONT_HERSHEY_SIMPLEX,
            1.2,
            (0, 0, 255),
            3
        )

    if len(blink_timestamps) > 0:

        cv2.putText(
            frame,
            f"Blinks: {len(blink_timestamps)}/{EMERGENCY_BLINK_COUNT}",
            (10, 126),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.6,
            (255, 150, 0),
            2
        )

    cv2.imshow("Stable Gesture & Blink Control", frame)

    if cv2.waitKey(1) & 0xFF == 27:
        break


# ---------- CLEANUP ----------
cap.release()
cv2.destroyAllWindows()

hands.close()
face_mesh.close()
arduino.close()
