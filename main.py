import cv2
import dlib
import numpy as np
import tkinter as tk
from tkinter import font as tkfont
from PIL import Image, ImageTk
import win32gui
import win32con
import win32api
import threading
import time
from screeninfo import get_monitors

class EyeTracker:
    def __init__(self):
        self.monitor = get_monitors()[0]
        self.screen_width = self.monitor.width
        self.screen_height = self.monitor.height
        
        # 初始化人脸检测器和特征点预测器
        self.detector = dlib.get_frontal_face_detector()
        self.predictor = dlib.shape_predictor("shape_predictor_68_face_landmarks.dat")
        
        # 校准点坐标
        self.calibration_points = [
            (50, 50),
            (self.screen_width - 50, 50),
            (50, self.screen_height - 50),
            (self.screen_width - 50, self.screen_height - 50)
        ]
        self.calibration_data = []
        self.current_point = 0
        
        # 初始化摄像头
        self.cap = cv2.VideoCapture(0)
        
        # 创建主窗口
        self.root = tk.Tk()
        self.root.withdraw()
        
        # 创建校准窗口
        self.calibration_window = tk.Toplevel(self.root)
        self.calibration_window.attributes('-fullscreen', True)
        self.calibration_window.configure(bg='black')
        
        # 创建校准提示标签
        self.instruction_font = tkfont.Font(family='Arial', size=24, weight='bold')
        self.instruction_label = tk.Label(
            self.calibration_window,
            text="请看向左上角，然后按下空格键",
            font=self.instruction_font,
            fg='white',
            bg='black'
        )
        self.instruction_label.place(relx=0.5, rely=0.5, anchor='center')
        
        # 创建校准目标点
        self.target_canvas = tk.Canvas(
            self.calibration_window,
            width=30,
            height=30,
            bg='black',
            highlightthickness=0
        )
        self.target = self.target_canvas.create_oval(5, 5, 25, 25, fill='red', outline='white', width=2)
        self.target_canvas.place(x=self.calibration_points[0][0], y=self.calibration_points[0][1], anchor='center')
        
        # 绑定空格键事件
        self.calibration_window.bind('<space>', self.calibrate_point)
        
        # 创建跟踪圆环窗口
        self.tracking_window = tk.Toplevel(self.root)
        self.tracking_window.withdraw()
        self.tracking_window.overrideredirect(True)
        self.tracking_window.attributes('-topmost', True, '-transparentcolor', 'black')
        self.tracking_window.configure(bg='black')
        
        # 创建圆环
        self.canvas = tk.Canvas(
            self.tracking_window,
            width=40,
            height=40,
            bg='black',
            highlightthickness=0
        )
        self.canvas.pack()
        self.ring = self.canvas.create_oval(5, 5, 35, 35, outline='white', width=2)
        
        # 初始化变量
        self.is_calibrating = True
        self.current_pos = [self.screen_width//2, self.screen_height//2]
        self.target_pos = [self.screen_width//2, self.screen_height//2]
        self.invert_x = True
        self.mouth_open_threshold = 0.2  # 嘴巴张开阈值
        self.mouth_open_state = None  # 记录嘴巴张开状态
        self.mouth_closed_state = None  # 记录嘴巴闭合状态
        self.mouse_pressed = False  # 添加鼠标按下状态跟踪
        
        # 启动追踪线程
        self.tracking_thread = threading.Thread(target=self.track_eyes)
        self.tracking_thread.daemon = True
        self.tracking_thread.start()
        
        # 启动平滑移动线程
        self.movement_thread = threading.Thread(target=self.smooth_movement)
        self.movement_thread.daemon = True
        self.movement_thread.start()
        
        self.calibration_window.mainloop()

    def calibrate_point(self, event=None):
        if self.current_point < len(self.calibration_points):
            # 获取当前面部特征
            ret, frame = self.cap.read()
            if ret:
                faces = self.detector(frame)
                if len(faces) > 0:
                    landmarks = self.predictor(frame, faces[0])
                    face_features = np.array([[p.x, p.y] for p in landmarks.parts()])
                    self.calibration_data.append((face_features, self.calibration_points[self.current_point]))
            
            self.current_point += 1
            
            if self.current_point < len(self.calibration_points):
                # 更新目标点位置
                x, y = self.calibration_points[self.current_point]
                self.target_canvas.place(x=x, y=y, anchor='center')
                
                # 更新提示文本
                corner_names = ["左上角", "右上角", "左下角", "右下角"]
                self.instruction_label.config(text=f"请看向{corner_names[self.current_point]}，然后按下空格键")
            else:
                self.ask_calibrate_left_eye()

    def ask_calibrate_left_eye(self):
        self.target_canvas.place_forget()
        self.instruction_label.config(text="请闭上嘴巴，然后按下空格键记录闭嘴状态")
        self.calibration_window.bind('<space>', self.record_mouth_closed_state)

    def calculate_mouth_aspect_ratio(self, mouth):
        # 使用嘴唇上下中部之间的距离
        # 上嘴唇中部点(62)和下嘴唇中部点(66)
        vertical = np.linalg.norm(mouth[13] - mouth[19])  # 62-66点的距离
        
        # 使用嘴角的水平距离
        # 左嘴角(48)和右嘴角(54)
        horizontal = np.linalg.norm(mouth[0] - mouth[6])  # 48-54点的距离
        
        ratio = vertical / (horizontal + 1e-6)  # 防止除以零
        return ratio

    def record_mouth_closed_state(self, event=None):
        ret, frame = self.cap.read()
        if ret:
            faces = self.detector(frame)
            if len(faces) > 0:
                landmarks = self.predictor(frame, faces[0])
                # 获取嘴巴关键点48-68关键点索引
                mouth = np.array([[landmarks.part(i).x, landmarks.part(i).y] for i in range(48, 68)])
                # 计算嘴巴开合度
                self.mouth_closed_state = self.calculate_mouth_aspect_ratio(mouth)
                print(f"闭嘴状态值: {self.mouth_closed_state}")  # 添加调试输出
                
                # 提示张嘴
                self.instruction_label.config(text="请张开嘴巴，然后按下空格键记录张嘴状态")
                self.calibration_window.bind('<space>', self.record_mouth_open_state)

    def record_mouth_open_state(self, event=None):
        ret, frame = self.cap.read()
        if ret:
            faces = self.detector(frame)
            if len(faces) > 0:
                landmarks = self.predictor(frame, faces[0])
                # 获取嘴巴关键点
                mouth = np.array([[landmarks.part(i).x, landmarks.part(i).y] for i in range(48, 68)])
                # 计算嘴巴开合度
                self.mouth_open_state = self.calculate_mouth_aspect_ratio(mouth)
                print(f"张嘴状态值: {self.mouth_open_state}")  # 添加调试输出
                self.complete_calibration()

    def get_screen_position(self, face_features):
        if not self.calibration_data:
            return self.screen_width//2, self.screen_height//2
            
        # 计算当前面部特征与校准数据的相对位置
        cal_features_min = np.min([features for features, _ in self.calibration_data], axis=0)
        cal_features_max = np.max([features for features, _ in self.calibration_data], axis=0)
        cal_features_range = cal_features_max - cal_features_min
        
        # 防止除以零
        cal_features_range = np.where(cal_features_range == 0, 1e-10, cal_features_range)
        
        # 计算归一化位置
        normalized_pos = (face_features - cal_features_min) / cal_features_range
        
        # 使用不同的缩放因子
        scale_factor_x = 1.5  # 水平方向的缩放
        scale_factor_y = 1.2  # 垂直方向的缩放
        
        # 使用眼睛和鼻子的点来计算位置
        # 眼睛索引36-47 鼻子索引27-35
        stable_points = np.concatenate([normalized_pos[36:48], normalized_pos[27:36]])
        center_x = np.nanmedian(stable_points[:, 0])  # 使用中位数
        center_y = np.nanmedian(stable_points[:, 1])
        
        # 确保值在有效范围内
        center_x = max(0, min(1, center_x)) if not np.isnan(center_x) and not np.isinf(center_x) else 0.5
        center_y = max(0, min(1, center_y)) if not np.isnan(center_y) and not np.isinf(center_y) else 0.5
        
        # 左右翻转
        if self.invert_x:
            center_x = 1.0 - center_x
        
        # 从中心点扩展范围
        x = int(self.screen_width * (0.5 + (center_x - 0.5) * scale_factor_x))
        y = int(self.screen_height * (0.5 + (center_y - 0.5) * scale_factor_y))
        
        # 限制屏幕范围
        x = max(0, min(self.screen_width, x))
        y = max(0, min(self.screen_height, y))
        
        return x, y

    def smooth_movement(self):
        while True:
            if not self.is_calibrating:
                # 使用不同的平滑系数
                smooth_factor_x = 0.1  # 水平方向的平滑系数
                smooth_factor_y = 0.05  # 纵向平滑系数减小以增加平滑度
                
                # 平滑移动
                dx = (self.target_pos[0] - self.current_pos[0]) * smooth_factor_x
                dy = (self.target_pos[1] - self.current_pos[1]) * smooth_factor_y
                
                self.current_pos[0] += dx
                self.current_pos[1] += dy
                
                try:
                    self.tracking_window.geometry(f'40x40+{int(self.current_pos[0])-20}+{int(self.current_pos[1])-20}')
                except:
                    pass
                    
            time.sleep(0.016)

    def complete_calibration(self):
        self.is_calibrating = False
        
        # 显示确认信息
        self.instruction_label.config(text="校准完成！")
        self.calibration_window.update()
        time.sleep(1)

        self.tracking_window.deiconify()
        self.tracking_window.update()
        
        self.calibration_window.destroy()

        self.root.withdraw()

    def track_eyes(self):
        while True:
            ret, frame = self.cap.read()
            if not ret:
                continue
                
            faces = self.detector(frame)
            if len(faces) > 0:
                landmarks = self.predictor(frame, faces[0])
                face_features = np.array([[p.x, p.y] for p in landmarks.parts()])
                
                if not self.is_calibrating:
                    # 检测嘴巴状态
                    mouth = np.array([[landmarks.part(i).x, landmarks.part(i).y] for i in range(48, 68)])
                    current_mouth_ratio = self.calculate_mouth_aspect_ratio(mouth)
                    
                    # 更新位置
                    x, y = self.get_screen_position(face_features)
                    self.target_pos = [
                        max(20, min(self.screen_width - 20, x)),
                        max(20, min(self.screen_height - 20, y))
                    ]
                    
                    # 嘴巴是否张开
                    threshold = (self.mouth_open_state + self.mouth_closed_state) / 2
                    is_mouth_open = current_mouth_ratio > threshold

                    # 移动小球
                    win32api.SetCursorPos((int(self.current_pos[0]), int(self.current_pos[1])))
                    
                    # 根据状态变化控制鼠标
                    if is_mouth_open and not self.mouse_pressed:
                        # 张嘴且鼠标未按下时，按下鼠标
                        win32api.mouse_event(win32con.MOUSEEVENTF_LEFTDOWN, 0, 0, 0, 0)
                        self.mouse_pressed = True
                    elif not is_mouth_open and self.mouse_pressed:
                        # 闭嘴且鼠标已按下时，释放鼠标
                        win32api.mouse_event(win32con.MOUSEEVENTF_LEFTUP, 0, 0, 0, 0)
                        self.mouse_pressed = False
            
            time.sleep(0.016)
            
    def smooth_movement(self):
        while True:
            if not self.is_calibrating:
                # 平滑移动
                dx = (self.target_pos[0] - self.current_pos[0]) * 0.1
                dy = (self.target_pos[1] - self.current_pos[1]) * 0.1
                
                self.current_pos[0] += dx
                self.current_pos[1] += dy
                
                try:
                    self.tracking_window.geometry(f'40x40+{int(self.current_pos[0])-20}+{int(self.current_pos[1])-20}')
                except:
                    pass
                    
            time.sleep(0.016)

if __name__ == "__main__":
    tracker = EyeTracker()