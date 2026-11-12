"""DIP 大作业 —— 选题三：特征点检测与匹配 / 单应配准。

模块划分:
    tum          TUM RGB-D 序列读取与图像对构造
    features     特征点检测(Harris 自实现 / SIFT / ORB / AKAZE)
    match        描述子匹配(KNN + 比值检验 + 交叉验证)
    homography   DLT + RANSAC(自实现, 单应/仿射)
    register     配准(透视变换 / 棋盘格与半透明叠加)
    viz          可视化(关键点、匹配连线、前后对比、配准结果)
    run          命令行入口
"""

__version__ = "0.1.0"
