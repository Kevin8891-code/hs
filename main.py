import sqlite3
import os
import sys
import tempfile
import re
from datetime import datetime
from typing import List, Dict

# 设置环境变量以支持中文输入法（必须在导入kivy之前设置）
os.environ['SDL_IME_SHOW_UI'] = '1'  # 启用IME UI显示
os.environ['SDL_VIDEO_ALLOW_SCREENSAVER'] = '0'

from kivy.app import App
from kivy.uix.boxlayout import BoxLayout
from kivy.uix.gridlayout import GridLayout
from kivy.uix.scrollview import ScrollView
from kivy.uix.textinput import TextInput
from kivy.uix.label import Label
from kivy.uix.button import Button
from kivy.uix.popup import Popup
from kivy.uix.modalview import ModalView
from kivy.uix.gridlayout import GridLayout
from kivy.uix.floatlayout import FloatLayout
from kivy.core.window import Window
from kivy.metrics import dp
from kivy.graphics import Color, Rectangle
from kivy.properties import ListProperty, StringProperty, BooleanProperty, NumericProperty
from kivy.core.text import LabelBase
from kivy.clock import Clock
import jieba

# 注册中文字体 - 使用系统微软雅黑字体
LabelBase.register(name='msyh', fn_regular='C:/Windows/Fonts/msyh.ttc')

class HSCodeChecker:
    def __init__(self):
        if getattr(sys, 'frozen', False):
            self.base_path = sys._MEIPASS
        else:
            self.base_path = os.path.dirname(os.path.abspath(__file__))

        self.temp_dir = tempfile.gettempdir()
        self.db_file = os.path.join(self.temp_dir, 'hs_code_db.sqlite3')

        self.initialize_database()

    def initialize_database(self):
        if not os.path.exists(self.db_file):
            self.create_database()
            self.populate_initial_data()

    def create_database(self):
        conn = sqlite3.connect(self.db_file)
        c = conn.cursor()

        c.execute('''
        CREATE TABLE IF NOT EXISTS hs_codes (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            hs_code TEXT UNIQUE,
            standard_name TEXT,
            mfn_rate REAL,
            general_rate REAL,
            tentative_rate REAL,
            vat_rate REAL,
            consumption_rate REAL
        )
        ''')

        c.execute('''
        CREATE VIRTUAL TABLE IF NOT EXISTS hs_codes_fts USING fts5(
            hs_code,
            standard_name,
            content=hs_codes,
            content_rowid=id
        )
        ''')

        c.execute('''
        CREATE TABLE IF NOT EXISTS metadata (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            excel_timestamp TEXT,
            excel_hash TEXT,
            last_updated TEXT
        )
        ''')

        conn.commit()
        conn.close()

    def populate_initial_data(self):
        conn = sqlite3.connect(self.db_file)
        c = conn.cursor()

        sample_data = [
            ('3923100010', '塑料制箱', 0.10, 0.80, 0.06, 0.13, 0.0),
            ('8422309090', '其他包装机器', 0.10, 0.30, 0.06, 0.13, 0.0),
            ('8517121000', '智能手机', 0.0, 0.30, None, 0.13, 0.0),
            ('4901100000', '书籍', 0.0, 0.30, None, 0.09, 0.0),
            ('6403990090', '其他鞋', 0.15, 0.50, 0.10, 0.13, 0.0),
            ('0201100010', '鲜或冷的整头及半头牛肉', 0.20, 0.70, None, 0.09, 0.0),
            ('0201200010', '鲜或冷的带骨牛肉', 0.12, 0.70, None, 0.09, 0.0),
            ('0201300010', '鲜或冷的去骨牛肉', 0.12, 0.70, None, 0.09, 0.0),
        ]

        for data in sample_data:
            c.execute('''
            INSERT INTO hs_codes (hs_code, standard_name, mfn_rate, general_rate, tentative_rate, vat_rate, consumption_rate)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            ''', data)

        c.execute('INSERT INTO hs_codes_fts(hs_codes_fts) VALUES(\'rebuild\')')

        last_updated = datetime.now().isoformat()
        c.execute('''
        INSERT INTO metadata (excel_timestamp, excel_hash, last_updated)
        VALUES (?, ?, ?)
        ''', ('sample', 'sample', last_updated))

        conn.commit()
        conn.close()

    def calculate_comprehensive_rate(self, mfn_rate, vat_rate, consumption_rate):
        if consumption_rate == 0:
            return mfn_rate + vat_rate + mfn_rate * vat_rate
        else:
            return (mfn_rate + consumption_rate + vat_rate + mfn_rate * vat_rate) / (1 - consumption_rate)

    def search(self, query: str) -> List[Dict]:
        """
        改进的搜索函数：
        1. 输入"牛"匹配所有包含"牛"的记录（如"牛肉"、"牛皮"等）
        2. 支持模糊匹配（输入"智手"可匹配"智能手机"）
        3. 支持HS编码数字匹配
        """
        conn = sqlite3.connect(self.db_file)
        conn.row_factory = sqlite3.Row
        c = conn.cursor()

        results = []
        query = query.strip()
        
        if not query:
            conn.close()
            return results

        # 策略1: 如果是纯数字，优先匹配HS编码
        if query.isdigit():
            c.execute('''
            SELECT hs_code, standard_name, mfn_rate, general_rate, tentative_rate, vat_rate, consumption_rate
            FROM hs_codes
            WHERE hs_code LIKE ?
            ORDER BY hs_code
            ''', (query + '%',))
            
            for row in c.fetchall():
                comprehensive_rate = self.calculate_comprehensive_rate(
                    row['mfn_rate'], row['vat_rate'], row['consumption_rate']
                )
                results.append({
                    'hs_code': row['hs_code'],
                    'standard_name': row['standard_name'],
                    'mfn_rate': row['mfn_rate'],
                    'general_rate': row['general_rate'],
                    'tentative_rate': row['tentative_rate'],
                    'vat_rate': row['vat_rate'],
                    'consumption_rate': row['consumption_rate'],
                    'comprehensive_rate': comprehensive_rate
                })
        
        # 策略2: 包含匹配 - 输入"牛"匹配所有包含"牛"的记录
        if not query.isdigit():
            # 使用LIKE %查询词% 匹配所有包含该词的记录
            c.execute('''
            SELECT hs_code, standard_name, mfn_rate, general_rate, tentative_rate, vat_rate, consumption_rate
            FROM hs_codes
            WHERE standard_name LIKE ?
            ORDER BY 
                CASE 
                    WHEN standard_name LIKE ? THEN 1  -- 以查询词开头优先
                    ELSE 2
                END,
                standard_name
            ''', ('%' + query + '%', query + '%'))
            
            for row in c.fetchall():
                comprehensive_rate = self.calculate_comprehensive_rate(
                    row['mfn_rate'], row['vat_rate'], row['consumption_rate']
                )
                result_dict = {
                    'hs_code': row['hs_code'],
                    'standard_name': row['standard_name'],
                    'mfn_rate': row['mfn_rate'],
                    'general_rate': row['general_rate'],
                    'tentative_rate': row['tentative_rate'],
                    'vat_rate': row['vat_rate'],
                    'consumption_rate': row['consumption_rate'],
                    'comprehensive_rate': comprehensive_rate
                }
                # 去重
                if not any(r['hs_code'] == result_dict['hs_code'] for r in results):
                    results.append(result_dict)
        
        # 策略3: FTS5全文搜索（增强匹配）
        if len(results) < 10 and not query.isdigit():
            try:
                # 使用FTS5的NEAR和*通配符进行更灵活的匹配
                c.execute('''
                SELECT hs_code, standard_name, mfn_rate, general_rate, tentative_rate, vat_rate, consumption_rate
                FROM hs_codes
                WHERE id IN (
                    SELECT rowid FROM hs_codes_fts WHERE hs_codes_fts MATCH ?
                )
                ''', (query,))
                
                for row in c.fetchall():
                    comprehensive_rate = self.calculate_comprehensive_rate(
                        row['mfn_rate'], row['vat_rate'], row['consumption_rate']
                    )
                    result_dict = {
                        'hs_code': row['hs_code'],
                        'standard_name': row['standard_name'],
                        'mfn_rate': row['mfn_rate'],
                        'general_rate': row['general_rate'],
                        'tentative_rate': row['tentative_rate'],
                        'vat_rate': row['vat_rate'],
                        'consumption_rate': row['consumption_rate'],
                        'comprehensive_rate': comprehensive_rate
                    }
                    # 去重
                    if not any(r['hs_code'] == result_dict['hs_code'] for r in results):
                        results.append(result_dict)
            except Exception as e:
                print(f"FTS search error: {e}")
        
        # 策略4: 模糊匹配（如"智手"匹配"智能手机"）
        if len(results) < 5 and not query.isdigit():
            # 移除空格，获取所有字符
            query_chars = list(query.replace(' ', ''))
            
            if len(query_chars) >= 2:
                # 构建模糊匹配模式：%智%手%
                fuzzy_pattern = '%' + '%'.join(query_chars) + '%'
                
                c.execute('''
                SELECT hs_code, standard_name, mfn_rate, general_rate, tentative_rate, vat_rate, consumption_rate
                FROM hs_codes
                WHERE standard_name LIKE ?
                ORDER BY 
                    CASE 
                        WHEN standard_name LIKE ? THEN 1
                        WHEN standard_name LIKE ? THEN 2
                        ELSE 3
                    END,
                    standard_name
                ''', (fuzzy_pattern, query + '%', '%' + query + '%'))
                
                for row in c.fetchall():
                    comprehensive_rate = self.calculate_comprehensive_rate(
                        row['mfn_rate'], row['vat_rate'], row['consumption_rate']
                    )
                    result_dict = {
                        'hs_code': row['hs_code'],
                        'standard_name': row['standard_name'],
                        'mfn_rate': row['mfn_rate'],
                        'general_rate': row['general_rate'],
                        'tentative_rate': row['tentative_rate'],
                        'vat_rate': row['vat_rate'],
                        'consumption_rate': row['consumption_rate'],
                        'comprehensive_rate': comprehensive_rate
                    }
                    # 去重
                    if not any(r['hs_code'] == result_dict['hs_code'] for r in results):
                        results.append(result_dict)

        conn.close()
        return results

    def get_last_updated(self):
        conn = sqlite3.connect(self.db_file)
        c = conn.cursor()

        c.execute('SELECT last_updated FROM metadata ORDER BY id DESC LIMIT 1')
        result = c.fetchone()

        conn.close()

        if result:
            return result[0]
        return "未更新"


class TaxCalculationDialog(ModalView):
    """税率计算对话框 - 支持双模式：
    1. 预填充模式（双击结果行）：显示商品数据，编码品名只读
    2. 空白模式（手动核算按钮）：空白表单，所有字段可编辑
    """
    
    def __init__(self, result=None, mode='prefilled', **kwargs):
        """
        :param result: 商品数据字典（预填充模式）或None（空白模式）
        :param mode: 'prefilled' 预填充模式, 'manual' 空白模式
        """
        super().__init__(**kwargs)
        self.size_hint = (0.85, 0.85)
        self.auto_dismiss = False
        self.background_color = (0.98, 0.99, 1, 1)  # 极淡蓝色背景
        
        # 模式设置
        self.mode = mode
        
        # 根据模式初始化数据
        if mode == 'manual' or result is None:
            # 空白模式：所有字段为空或零
            self.result = {
                'hs_code': '',
                'standard_name': '',
                'mfn_rate': 0,
                'vat_rate': 0,
                'consumption_rate': 0
            }
            self.original_result = self.result.copy()
        else:
            # 预填充模式：使用传入的数据
            self.result = result.copy()
            self.original_result = result.copy()
        
        # 货值单位（默认元）
        self.value_unit = '元'  # '元' 或 '万元'
        
        # 标记是否有编辑（用于关闭确认）
        self.has_edited = False
        
        self.build_ui()
        self.calculate_comprehensive_rate()
        self.calculate_tax_evasion()
    
    def build_ui(self):
        """构建对话框UI - 根据模式显示不同内容"""
        main_layout = BoxLayout(orientation='vertical', padding=dp(15), spacing=dp(10))
        
        # 标题区域 - 使用清新的蓝色渐变效果
        title_layout = BoxLayout(size_hint_y=None, height=dp(70), orientation='vertical', padding=dp(10))
        with title_layout.canvas.before:
            Color(0.23, 0.51, 0.96, 1)  # 清新的天蓝色
            self.title_rect = Rectangle(size=title_layout.size, pos=title_layout.pos)
        title_layout.bind(size=self._update_title_rect, pos=self._update_title_rect)
        
        # 根据模式设置标题
        if self.mode == 'manual':
            title_text = '手动核算'
            subtitle_text = '自由录入税率进行核算'
        else:
            title_text = '商品核算'
            subtitle_text = f"HS编码：{self.result['hs_code']}"
        
        title_label = Label(
            text=title_text,
            font_size=dp(20),
            color=(1, 1, 1, 1),  # 白色文字
            font_name='msyh',
            bold=True,
            size_hint_y=0.5
        )
        
        subtitle_label = Label(
            text=subtitle_text,
            font_size=dp(14),
            color=(0.95, 0.97, 1, 1),  # 极淡蓝色文字
            font_name='msyh',
            size_hint_y=0.5
        )
        
        title_layout.add_widget(title_label)
        title_layout.add_widget(subtitle_label)
        main_layout.add_widget(title_layout)
        
        # 分隔线 - 使用淡蓝色
        separator = BoxLayout(size_hint_y=None, height=dp(2))
        with separator.canvas:
            Color(0.65, 0.85, 0.98, 1)  # 淡蓝色
            Rectangle(pos=separator.pos, size=separator.size)
        separator.bind(pos=lambda obj, val: setattr(separator.canvas.children[-1], 'pos', val))
        separator.bind(size=lambda obj, val: setattr(separator.canvas.children[-1], 'size', val))
        main_layout.add_widget(separator)
        
        # 中间分栏区域
        content_layout = BoxLayout(orientation='horizontal', spacing=dp(15))
        
        # 左侧：基础税率输入区 - 使用淡蓝色背景
        left_panel = BoxLayout(orientation='vertical', size_hint_x=0.5, spacing=dp(10), padding=dp(10))
        with left_panel.canvas.before:
            Color(0.92, 0.96, 1, 1)  # 极淡蓝色背景
            self.left_rect = Rectangle(size=left_panel.size, pos=left_panel.pos)
        left_panel.bind(size=self._update_left_rect, pos=self._update_left_rect)
        
        left_title = Label(
            text='基础税率输入区',
            font_size=dp(15),
            color=(0.13, 0.42, 0.85, 1),  # 深蓝色标题
            font_name='msyh',
            bold=True,
            size_hint_y=None,
            height=dp(35)
        )
        left_panel.add_widget(left_title)
        
        # 关税税率输入
        self.tariff_input = self._create_rate_input(
            '关税税率：', 
            self.result['mfn_rate'] * 100,
            left_panel
        )
        
        # 增值税率输入
        self.vat_input = self._create_rate_input(
            '增值税率：', 
            self.result['vat_rate'] * 100,
            left_panel
        )
        
        # 消费税率输入
        consumption_rate = self.result['consumption_rate'] * 100 if self.result['consumption_rate'] else 0
        self.consumption_input = self._create_rate_input(
            '消费税率：', 
            consumption_rate,
            left_panel
        )
        
        content_layout.add_widget(left_panel)
        
        # 右侧：复合计算结果区 - 使用淡绿色背景
        right_panel = BoxLayout(orientation='vertical', size_hint_x=0.5, spacing=dp(10), padding=dp(10))
        with right_panel.canvas.before:
            Color(0.93, 0.98, 0.95, 1)  # 极淡绿色背景
            self.right_rect = Rectangle(size=right_panel.size, pos=right_panel.pos)
        right_panel.bind(size=self._update_right_rect, pos=self._update_right_rect)
        
        right_title = Label(
            text='复合计算结果区',
            font_size=dp(15),
            color=(0.1, 0.55, 0.35, 1),  # 深绿色标题
            font_name='msyh',
            bold=True,
            size_hint_y=None,
            height=dp(35)
        )
        right_panel.add_widget(right_title)
        
        # 综合税率显示（只读，蓝色加粗）
        comprehensive_layout = BoxLayout(orientation='vertical', spacing=dp(5))
        comprehensive_label = Label(
            text='综合税率：',
            font_size=dp(14),
            color=(0.35, 0.35, 0.35, 1),
            font_name='msyh',
            size_hint_y=None,
            height=dp(25)
        )
        self.comprehensive_value_label = Label(
            text='0.00%',
            font_size=dp(32),
            color=(0.05, 0.45, 0.95, 1),  # 亮蓝色
            font_name='msyh',
            bold=True
        )
        comprehensive_layout.add_widget(comprehensive_label)
        comprehensive_layout.add_widget(self.comprehensive_value_label)
        right_panel.add_widget(comprehensive_layout)
        
        content_layout.add_widget(right_panel)
        main_layout.add_widget(content_layout)
        
        # 底部区域：货值输入和偷逃税额 - 使用淡橙色背景
        bottom_layout = BoxLayout(orientation='vertical', size_hint_y=None, height=dp(130), spacing=dp(10), padding=dp(10))
        with bottom_layout.canvas.before:
            Color(1, 0.97, 0.92, 1)  # 极淡橙色背景
            self.bottom_rect = Rectangle(size=bottom_layout.size, pos=bottom_layout.pos)
        bottom_layout.bind(size=self._update_bottom_rect, pos=self._update_bottom_rect)
        
        # 分隔线 - 使用淡橙色
        separator2 = BoxLayout(size_hint_y=None, height=dp(2))
        with separator2.canvas:
            Color(1, 0.85, 0.7, 1)  # 淡橙色
            Rectangle(pos=separator2.pos, size=separator2.size)
        separator2.bind(pos=lambda obj, val: setattr(separator2.canvas.children[-1], 'pos', val))
        separator2.bind(size=lambda obj, val: setattr(separator2.canvas.children[-1], 'size', val))
        bottom_layout.add_widget(separator2)
        
        # 货值输入行
        value_layout = BoxLayout(orientation='horizontal', size_hint_y=None, height=dp(40), spacing=dp(10))
        value_label = Label(
            text='走私货值：',
            font_size=dp(14),
            color=(0.45, 0.35, 0.25, 1),  # 深棕色
            font_name='msyh',
            size_hint_x=0.2,
            bold=True
        )
        
        self.value_input = TextInput(
            text='',
            hint_text='请输入货值',
            font_size=dp(14),
            font_name='msyh',
            multiline=False,
            input_filter='float',
            size_hint_x=0.5,
            background_color=(1, 1, 1, 1),
            use_bubble=True,
            use_handles=True
        )
        self.value_input.bind(text=self.on_value_changed)
        # 点击时自动选中所有文本
        self.value_input.bind(focus=self._on_input_focus)
        
        # 单位切换按钮 - 使用清新的蓝色
        self.unit_button = Button(
            text='元',
            font_size=dp(12),
            font_name='msyh',
            size_hint_x=0.15,
            background_color=(0.25, 0.65, 0.95, 1),  # 天蓝色
            color=(1, 1, 1, 1)  # 白色文字
        )
        self.unit_button.bind(on_press=self.toggle_unit)
        
        value_layout.add_widget(value_label)
        value_layout.add_widget(self.value_input)
        value_layout.add_widget(self.unit_button)
        bottom_layout.add_widget(value_layout)
        
        # 偷逃税额显示
        tax_layout = BoxLayout(orientation='horizontal', size_hint_y=None, height=dp(45), spacing=dp(10))
        tax_label = Label(
            text='偷逃税额：',
            font_size=dp(14),
            color=(0.45, 0.35, 0.25, 1),  # 深棕色
            font_name='msyh',
            size_hint_x=0.2,
            bold=True
        )
        self.tax_value_label = Label(
            text='—',
            font_size=dp(22),
            color=(0.95, 0.35, 0.25, 1),  # 珊瑚红色
            font_name='msyh',
            bold=True,
            size_hint_x=0.65,
            halign='left'
        )
        self.tax_value_label.bind(size=self.tax_value_label.setter('text_size'))
        
        tax_layout.add_widget(tax_label)
        tax_layout.add_widget(self.tax_value_label)
        bottom_layout.add_widget(tax_layout)
        
        main_layout.add_widget(bottom_layout)
        
        # 按钮区域 - 使用清新的配色
        button_layout = BoxLayout(orientation='horizontal', size_hint_y=None, height=dp(50), spacing=dp(15))
        
        reset_button = Button(
            text='重置税率',
            font_size=dp(14),
            font_name='msyh',
            size_hint_x=0.3,
            background_color=(0.55, 0.75, 0.95, 1),  # 淡蓝色
            color=(1, 1, 1, 1)  # 白色文字
        )
        reset_button.bind(on_press=self.reset_rates)
        
        close_button = Button(
            text='关闭',
            font_size=dp(14),
            font_name='msyh',
            size_hint_x=0.3,
            background_color=(0.95, 0.55, 0.55, 1),  # 淡红色
            color=(1, 1, 1, 1)  # 白色文字
        )
        close_button.bind(on_press=self.on_close)
        
        button_layout.add_widget(reset_button)
        button_layout.add_widget(close_button)
        
        main_layout.add_widget(button_layout)
        
        self.add_widget(main_layout)
    
    def _update_title_rect(self, instance, value):
        """更新标题区域背景"""
        self.title_rect.size = instance.size
        self.title_rect.pos = instance.pos
    
    def _update_left_rect(self, instance, value):
        """更新左侧区域背景"""
        self.left_rect.size = instance.size
        self.left_rect.pos = instance.pos
    
    def _update_right_rect(self, instance, value):
        """更新右侧区域背景"""
        self.right_rect.size = instance.size
        self.right_rect.pos = instance.pos
    
    def _update_bottom_rect(self, instance, value):
        """更新底部区域背景"""
        self.bottom_rect.size = instance.size
        self.bottom_rect.pos = instance.pos
    
    def _create_rate_input(self, label_text, initial_value, parent):
        """创建税率输入控件"""
        layout = BoxLayout(orientation='horizontal', size_hint_y=None, height=dp(40), spacing=dp(5))
        
        label = Label(
            text=label_text,
            font_size=dp(13),
            color=(0.25, 0.35, 0.55, 1),  # 深蓝色
            font_name='msyh',
            size_hint_x=0.35,
            halign='right'
        )
        label.bind(size=label.setter('text_size'))
        
        input_field = TextInput(
            text=f"{initial_value:.2f}",
            font_size=dp(14),
            font_name='msyh',
            multiline=False,
            input_filter='float',
            size_hint_x=0.45,
            background_color=(1, 1, 1, 1),  # 白色背景
            foreground_color=(0.15, 0.35, 0.65, 1),  # 深蓝色文字
            cursor_color=(0.25, 0.55, 0.95, 1),  # 蓝色光标
            use_bubble=True,
            use_handles=True
        )
        input_field.bind(text=self.on_rate_changed)
        # 点击时自动选中所有文本
        input_field.bind(focus=self._on_input_focus)
        
        unit_label = Label(
            text='%',
            font_size=dp(14),
            color=(0.45, 0.45, 0.55, 1),  # 灰色
            font_name='msyh',
            size_hint_x=0.1
        )
        
        layout.add_widget(label)
        layout.add_widget(input_field)
        layout.add_widget(unit_label)
        parent.add_widget(layout)
        
        return input_field
    
    def _on_input_focus(self, instance, value):
        """输入框获得焦点时清空文本（便于直接输入新值）"""
        if value:  # 获得焦点
            instance.text = ''
    
    def on_rate_changed(self, instance, value):
        """税率输入变化时触发"""
        self.has_edited = True
        self.calculate_comprehensive_rate()
        self.calculate_tax_evasion()
    
    def on_value_changed(self, instance, value):
        """货值输入变化时触发"""
        self.has_edited = True
        self.calculate_tax_evasion()
    
    def toggle_unit(self, instance):
        """切换货值单位"""
        self.has_edited = True
        if self.value_unit == '万元':
            self.value_unit = '元'
            self.unit_button.text = '元'
        else:
            self.value_unit = '万元'
            self.unit_button.text = '万元'
        self.calculate_tax_evasion()
    
    def calculate_comprehensive_rate(self):
        """计算综合税率
        公式：综合税率 = (关税税率 + 消费税税率 + 增值税税率 + 关税税率 × 增值税税率) / (1 - 消费税税率)
        注意：所有税率输入为百分比，计算时需转换为小数
        """
        try:
            # 获取输入值并转换为小数
            tariff_rate = float(self.tariff_input.text or 0) / 100
            vat_rate = float(self.vat_input.text or 0) / 100
            consumption_rate = float(self.consumption_input.text or 0) / 100
            
            # 只验证输入为非负数，不设置上限
            if tariff_rate < 0:
                self.tariff_input.background_color = (1, 0.8, 0.8, 1)
                return
            else:
                self.tariff_input.background_color = (1, 1, 1, 1)
            
            if vat_rate < 0:
                self.vat_input.background_color = (1, 0.8, 0.8, 1)
                return
            else:
                self.vat_input.background_color = (1, 1, 1, 1)
            
            if consumption_rate < 0:
                self.consumption_input.background_color = (1, 0.8, 0.8, 1)
                return
            else:
                self.consumption_input.background_color = (1, 1, 1, 1)
            
            # 计算综合税率
            # 公式：综合税率 = (关税 + 消费税 + 增值税 + 关税×增值税) / (1 - 消费税)
            if consumption_rate >= 1:
                # 避免除零
                comprehensive_rate = 0
            else:
                numerator = tariff_rate + consumption_rate + vat_rate + (tariff_rate * vat_rate)
                denominator = 1 - consumption_rate
                comprehensive_rate = numerator / denominator if denominator != 0 else 0
            
            # 更新显示
            self.comprehensive_value_label.text = f"{comprehensive_rate * 100:.2f}%"
            self.current_comprehensive_rate = comprehensive_rate
            
            # 空白模式下提示零税率
            if self.mode == 'manual' and tariff_rate == 0 and vat_rate == 0 and consumption_rate == 0:
                self.comprehensive_value_label.text = "0.00%"
                # 可以在这里添加提示，但暂时只在标签显示
            
        except ValueError:
            self.comprehensive_value_label.text = "输入错误"
    
    def calculate_tax_evasion(self):
        """计算偷逃税额"""
        try:
            value_text = self.value_input.text.strip()
            if not value_text:
                self.tax_value_label.text = "—"
                return
            
            value = float(value_text)
            if value < 0:
                self.tax_value_label.text = "—"
                return
            
            # 根据单位转换货值
            if self.value_unit == '万元':
                value_in_yuan = value * 10000
            else:
                value_in_yuan = value
            
            # 获取当前综合税率
            comprehensive_rate = getattr(self, 'current_comprehensive_rate', 0)
            
            # 计算偷逃税额
            tax_evasion = value_in_yuan * comprehensive_rate
            
            # 格式化显示
            if tax_evasion >= 10000:
                self.tax_value_label.text = f"{tax_evasion/10000:.2f}万元"
            else:
                self.tax_value_label.text = f"{tax_evasion:.2f}元"
            
        except ValueError:
            self.tax_value_label.text = "—"
    
    def reset_rates(self, instance):
        """重置税率到初始值"""
        self.tariff_input.text = f"{self.original_result['mfn_rate'] * 100:.2f}"
        self.vat_input.text = f"{self.original_result['vat_rate'] * 100:.2f}"
        consumption_rate = self.original_result['consumption_rate'] * 100 if self.original_result['consumption_rate'] else 0
        self.consumption_input.text = f"{consumption_rate:.2f}"
    
    def on_close(self, instance):
        """关闭对话框"""
        self.dismiss()


class ResultRow(BoxLayout):
    """结果行，支持点击选中"""
    
    # 类变量，存储所有行实例
    all_rows = []
    
    def __init__(self, result, **kwargs):
        super().__init__(**kwargs)
        self.orientation = 'horizontal'
        self.size_hint_y = None
        self.height = dp(70)  # 增加高度以完整显示品名
        self.padding = dp(5)
        self.spacing = dp(2)
        
        # 保存结果数据
        self.result = result
        
        # 添加到类实例列表
        ResultRow.all_rows.append(self)
        
        # 标记是否被选中
        self.is_selected = False
        
        # 保存原始背景色和选中背景色
        self.normal_color = (0.95, 0.95, 0.95, 1)
        self.selected_color = (0.7, 0.85, 1, 1)  # 淡蓝色
        self.hover_color = (0.85, 0.9, 0.95, 1)  # 悬停颜色
        
        with self.canvas.before:
            Color(*self.normal_color)
            self.rect = Rectangle(size=self.size, pos=self.pos)
        self.bind(size=self._update_rect, pos=self._update_rect)

        # 文字颜色设为黑色
        text_color = (0, 0, 0, 1)

        hs_code = Label(
            text=result['hs_code'],
            size_hint_x=0.12,
            font_size=dp(12),
            halign='center',
            valign='middle',
            font_name='msyh',
            color=text_color
        )
        hs_code.bind(size=hs_code.setter('text_size'))

        standard_name = Label(
            text=result['standard_name'],
            size_hint_x=0.25,
            font_size=dp(12),
            halign='left',
            valign='middle',
            font_name='msyh',
            color=text_color
        )
        standard_name.bind(size=standard_name.setter('text_size'))

        mfn_rate = f"{result['mfn_rate'] * 100:.2f}%"
        mfn_label = Label(
            text=mfn_rate,
            size_hint_x=0.09,
            font_size=dp(12),
            halign='center',
            valign='middle',
            font_name='msyh',
            color=text_color
        )
        mfn_label.bind(size=mfn_label.setter('text_size'))

        general_rate = f"{result['general_rate'] * 100:.2f}%"
        general_label = Label(
            text=general_rate,
            size_hint_x=0.09,
            font_size=dp(12),
            halign='center',
            valign='middle',
            font_name='msyh',
            color=text_color
        )
        general_label.bind(size=general_label.setter('text_size'))

        tentative_rate = f"{result['tentative_rate'] * 100:.2f}%" if result['tentative_rate'] else ""
        tentative_label = Label(
            text=tentative_rate,
            size_hint_x=0.09,
            font_size=dp(12),
            halign='center',
            valign='middle',
            font_name='msyh',
            color=text_color
        )
        tentative_label.bind(size=tentative_label.setter('text_size'))

        vat_rate = f"{result['vat_rate'] * 100:.2f}%"
        vat_label = Label(
            text=vat_rate,
            size_hint_x=0.09,
            font_size=dp(12),
            halign='center',
            valign='middle',
            font_name='msyh',
            color=text_color
        )
        vat_label.bind(size=vat_label.setter('text_size'))

        consumption_rate = f"{result['consumption_rate'] * 100:.2f}%" if result['consumption_rate'] else ""
        consumption_label = Label(
            text=consumption_rate,
            size_hint_x=0.09,
            font_size=dp(12),
            halign='center',
            valign='middle',
            font_name='msyh',
            color=text_color
        )
        consumption_label.bind(size=consumption_label.setter('text_size'))

        comprehensive_rate = f"{result['comprehensive_rate'] * 100:.2f}%"
        comprehensive_label = Label(
            text=comprehensive_rate,
            size_hint_x=0.18,
            font_size=dp(12),
            halign='center',
            valign='middle',
            color=(0, 0.5, 0, 1),
            font_name='msyh'
        )
        comprehensive_label.bind(size=comprehensive_label.setter('text_size'))

        self.add_widget(hs_code)
        self.add_widget(standard_name)
        self.add_widget(mfn_label)
        self.add_widget(general_label)
        self.add_widget(tentative_label)
        self.add_widget(vat_label)
        self.add_widget(consumption_label)
        self.add_widget(comprehensive_label)
        
        # 绑定点击事件
        self.bind(on_touch_down=self.on_row_touch_down)
    
    def on_row_touch_down(self, instance, touch):
        """处理行点击事件 - 支持单击选中和双击打开税率计算对话框"""
        if self.collide_point(*touch.pos):
            # 检查是否为双击
            if touch.is_double_tap:
                # 双击打开税率计算对话框
                self.open_tax_dialog()
                return True
            
            # 单击：取消其他行的选中状态
            for row in ResultRow.all_rows:
                if row != self and row.is_selected:
                    row.deselect()
            
            # 切换当前行的选中状态
            if self.is_selected:
                self.deselect()
            else:
                self.select()
            return True
        return False
    
    def open_tax_dialog(self):
        """打开税率计算对话框"""
        dialog = TaxCalculationDialog(self.result)
        dialog.open()
    
    def select(self):
        """选中当前行"""
        self.is_selected = True
        self._update_background_color(self.selected_color)
    
    def deselect(self):
        """取消选中当前行"""
        self.is_selected = False
        self._update_background_color(self.normal_color)
    
    def _update_background_color(self, color):
        """更新背景颜色"""
        self.canvas.before.clear()
        with self.canvas.before:
            Color(*color)
            self.rect = Rectangle(size=self.size, pos=self.pos)
    
    @classmethod
    def clear_all_selections(cls):
        """清除所有行的选中状态"""
        for row in cls.all_rows:
            row.deselect()
    
    @classmethod
    def clear_row_list(cls):
        """清空行列表（在重新搜索时调用）"""
        cls.all_rows.clear()

    def _update_rect(self, instance, value):
        self.rect.size = instance.size
        self.rect.pos = instance.pos


class HeaderRow(BoxLayout):
    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.orientation = 'horizontal'
        self.size_hint_y = None
        self.height = dp(40)
        self.padding = dp(5)
        self.spacing = dp(2)

        with self.canvas.before:
            Color(0.2, 0.4, 0.6, 1)
            self.rect = Rectangle(size=self.size, pos=self.pos)
        self.bind(size=self._update_rect, pos=self._update_rect)

        headers = ['HS编码', '标准品名', '最惠国', '普通', '暂定', '增值税', '消费税', '综合税率']
        widths = [0.12, 0.25, 0.09, 0.09, 0.09, 0.09, 0.09, 0.18]

        for header, width in zip(headers, widths):
            label = Label(
                text=header,
                size_hint_x=width,
                font_size=dp(13),
                halign='center',
                valign='middle',
                color=(1, 1, 1, 1),
                bold=True,
                font_name='msyh'
            )
            label.bind(size=label.setter('text_size'))
            self.add_widget(label)

    def _update_rect(self, instance, value):
        self.rect.size = instance.size
        self.rect.pos = instance.pos


class SearchTextInput(TextInput):
    """自定义TextInput，支持实时搜索和中文输入法"""
    
    def __init__(self, **kwargs):
        # 设置默认参数以支持中文输入法
        kwargs.setdefault('use_bubble', True)
        kwargs.setdefault('use_handles', True)
        kwargs.setdefault('allow_copy', True)
        super().__init__(**kwargs)
        self.search_callback = None
        self._search_trigger = None
        self._ime_composing = False  # 标记是否正在输入法组合中
    
    def set_search_callback(self, callback):
        self.search_callback = callback
    
    def on_text(self, instance, value):
        # 如果正在输入法组合中，不触发搜索
        if self._ime_composing:
            return
            
        # 取消之前的定时器
        if self._search_trigger:
            self._search_trigger.cancel()
        
        # 延迟300ms执行搜索，避免频繁搜索
        self._search_trigger = Clock.schedule_once(self._do_search, 0.3)
    
    def _do_search(self, dt):
        if self.search_callback and not self._ime_composing:
            self.search_callback(self.text)
    
    def insert_text(self, substring, from_undo=False):
        # 调用父类方法插入文本
        super().insert_text(substring, from_undo=from_undo)
    

    
    def on_cursor(self, instance, value):
        # 光标位置改变时，确保输入法候选框位置正确
        super().on_cursor(instance, value)


class MainLayout(BoxLayout):
    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.orientation = 'vertical'
        self.padding = dp(10)
        self.spacing = dp(5)

        self.checker = HSCodeChecker()

        title_label = Label(
            text='三人刑HS编码税率查询器',
            size_hint_y=None,
            height=dp(50),
            font_size=dp(24),
            color=(0.2, 0.4, 0.6, 1),
            font_name='msyh'
        )
        self.add_widget(title_label)

        search_layout = BoxLayout(
            size_hint_y=None,
            height=dp(50),
            spacing=dp(5)
        )

        # 使用自定义的SearchTextInput实现实时搜索
        self.search_input = SearchTextInput(
            hint_text='请输入HS编码或商品名称（实时搜索）',
            size_hint_x=1.0,  # 占满整个宽度
            font_size=dp(16),
            multiline=False,
            font_name='msyh'
        )
        self.search_input.set_search_callback(self.on_search_text)

        search_layout.add_widget(self.search_input)
        self.add_widget(search_layout)

        self.header = HeaderRow()
        self.add_widget(self.header)

        self.scroll_view = ScrollView()
        self.results_layout = BoxLayout(
            orientation='vertical',
            size_hint_y=None,
            spacing=dp(2)
        )
        self.results_layout.bind(minimum_height=self.results_layout.setter('height'))
        self.scroll_view.add_widget(self.results_layout)
        self.add_widget(self.scroll_view)

        # 底部区域：手动核算按钮 + 广告语 + 状态栏
        bottom_layout = BoxLayout(orientation='vertical', size_hint_y=None, height=dp(100), spacing=dp(8))
        
        # 添加底部间距，避免遮挡表格内容
        bottom_spacing = BoxLayout(size_hint_y=None, height=dp(10))
        bottom_layout.add_widget(bottom_spacing)
        
        # 手动核算按钮行
        button_row = BoxLayout(orientation='horizontal', size_hint_y=None, height=dp(35), spacing=dp(10))
        
        # 左下角手动核算按钮
        self.manual_calc_button = Button(
            text='✎ 手动核算',
            font_size=dp(13),
            font_name='msyh',
            size_hint_x=None,
            width=dp(120),
            background_color=(0.25, 0.65, 0.95, 1),  # 天蓝色
            color=(1, 1, 1, 1)  # 白色文字
        )
        self.manual_calc_button.bind(on_press=self.open_manual_calc_dialog)
        
        # 添加弹性空间，让按钮靠左
        button_row.add_widget(self.manual_calc_button)
        button_row.add_widget(BoxLayout())  # 弹性空间
        
        bottom_layout.add_widget(button_row)
        
        # 添加广告语
        self.slogan_label = Label(
            text='走私辩护，找三人刑',
            size_hint_y=None,
            height=dp(25),
            font_size=dp(14),
            color=(0.8, 0.2, 0.2, 1),  # 红色醒目
            font_name='msyh'
        )
        bottom_layout.add_widget(self.slogan_label)

        status_text = f"数据更新时间: {self.checker.get_last_updated()}"
        self.status_label = Label(
            text=status_text,
            size_hint_y=None,
            height=dp(20),
            font_size=dp(12),
            color=(0.5, 0.5, 0.5, 1),
            font_name='msyh'
        )
        bottom_layout.add_widget(self.status_label)
        
        self.add_widget(bottom_layout)

        self.update_results([])
        
        # 绑定键盘事件
        Window.bind(on_key_down=self.on_key_down)

    def open_manual_calc_dialog(self, instance):
        """打开手动核算对话框（空白模式）"""
        dialog = TaxCalculationDialog(result=None, mode='manual')
        dialog.open()
    
    def on_key_down(self, window, keycode, scancode, codepoint, modifier):
        """处理键盘事件，支持方向键导航"""
        # 获取所有结果行
        rows = ResultRow.all_rows
        if not rows:
            return False
        
        # 找到当前选中的行索引
        current_index = -1
        for i, row in enumerate(rows):
            if row.is_selected:
                current_index = i
                break
        
        # 上方向键 - 向上移动
        if keycode == 273:  # 上方向键
            if current_index > 0:
                if current_index >= 0:
                    rows[current_index].deselect()
                rows[current_index - 1].select()
                self.scroll_to_row(rows[current_index - 1], direction='up')
            elif current_index == -1 and rows:
                # 如果没有选中行，选中最后一行
                rows[-1].select()
                self.scroll_to_row(rows[-1], direction='up')
            return True
        
        # 下方向键 - 向下移动
        elif keycode == 274:  # 下方向键
            if current_index < len(rows) - 1:
                if current_index >= 0:
                    rows[current_index].deselect()
                rows[current_index + 1].select()
                self.scroll_to_row(rows[current_index + 1], direction='down')
            elif current_index == -1 and rows:
                # 如果没有选中行，选中第一行
                rows[0].select()
                self.scroll_to_row(rows[0], direction='down')
            return True
        
        return False
    
    def scroll_to_row(self, row, direction='down'):
        """滚动到指定行，确保选中行在可视区域的最上一行或最下一行"""
        # 使用Kivy的scroll_to方法直接滚动到指定widget
        if row in self.results_layout.children:
            # 获取当前选中行的索引
            current_index = ResultRow.all_rows.index(row) if row in ResultRow.all_rows else -1
            if current_index < 0:
                return
            
            # 获取可视区域内的行数（减去2行，为底部广告语和状态栏预留空间）
            scroll_view_height = self.scroll_view.height
            row_height = 72  # dp
            # 预留2行的空间给底部广告语和状态栏，避免遮挡
            visible_rows = max(1, int(scroll_view_height / row_height) - 2)
            
            # 获取当前滚动位置对应的起始行索引
            current_scroll_y = self.scroll_view.scroll_y
            total_rows = len(ResultRow.all_rows)
            
            # 计算当前可视区域的起始和结束行索引
            # scroll_y: 1 = 顶部, 0 = 底部
            scroll_offset = (1 - current_scroll_y) * max(0, total_rows - visible_rows)
            view_start = int(scroll_offset)
            view_end = min(view_start + visible_rows, total_rows)
            
            # 判断选中行是否在可视区域内
            if view_start <= current_index < view_end:
                return  # 已经在可视区域内，不需要滚动
            
            # 根据方向计算目标滚动位置
            if direction == 'up':
                # 向上滚动：选中行显示在最上一行
                target_index = current_index
            else:
                # 向下滚动：选中行显示在最下一行（但要预留底部空间）
                target_index = current_index - visible_rows + 1
            
            # 确保索引在有效范围内
            max_scroll_index = max(0, total_rows - visible_rows)
            target_index = max(0, min(target_index, max_scroll_index))
            
            # 计算scroll_y值 (1 = 顶部, 0 = 底部)
            if total_rows <= visible_rows:
                target_scroll = 1  # 所有行都能显示，滚动到顶部
            else:
                target_scroll = 1 - (target_index / max_scroll_index)
                target_scroll = max(0, min(1, target_scroll))
            
            # 使用动画平滑滚动
            from kivy.animation import Animation
            anim = Animation(scroll_y=target_scroll, duration=0.2)
            anim.start(self.scroll_view)

    def on_search_text(self, text):
        """实时搜索回调"""
        if text:
            results = self.checker.search(text)
            self.update_results(results)
        else:
            self.update_results([])

    def update_results(self, results):
        # 清空行列表和选中状态
        ResultRow.clear_row_list()
        self.results_layout.clear_widgets()

        if not results:
            no_result = Label(
                text='暂无搜索结果',
                size_hint_y=None,
                height=dp(100),
                font_size=dp(16),
                color=(0.5, 0.5, 0.5, 1),
                font_name='msyh'
            )
            self.results_layout.add_widget(no_result)
        else:
            for result in results:
                row = ResultRow(result)
                self.results_layout.add_widget(row)


class HSCodeApp(App):
    title = '三人刑HS编码税率查询器'
    
    def build(self):
        Window.clearcolor = (1, 1, 1, 1)
        return MainLayout()


if __name__ == '__main__':
    HSCodeApp().run()
