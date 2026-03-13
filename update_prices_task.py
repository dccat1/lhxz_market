import sys
import os

# 将当前文件所在目录添加到系统路径，以便导入 app 模块
sys.path.append(os.path.dirname(os.path.abspath(__file__)))

from app import update_all_prices

if __name__ == '__main__':
    print("开始执行价格更新任务...")
    update_all_prices()
    print("价格更新任务完成。")