#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""合成训练入口（本地测试材料，不是真实项目代码）。

用法：
    python analyze.py --config config.json
"""

import argparse
import random

import numpy as np
import torch


def build_parser():
    # 参数默认值与 config.json 保持一致；仅用于测试抽取，不会真正训练
    parser = argparse.ArgumentParser()
    parser.add_argument("--config", default="config.json")
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--batch-size", type=int, default=32)
    parser.add_argument("--lr", type=float, default=1e-4)
    parser.add_argument("--max-steps", type=int, default=100000)
    return parser


def main():
    args = build_parser().parse_args()
    # 固定随机种子；具体版本与提交号由运行环境决定
    random.seed(args.seed)
    np.random.seed(args.seed)
    torch.manual_seed(args.seed)
    print("config=%s seed=%s batch_size=%s lr=%s max_steps=%s" % (
        args.config, args.seed, args.batch_size, args.lr, args.max_steps))


if __name__ == "__main__":
    main()
