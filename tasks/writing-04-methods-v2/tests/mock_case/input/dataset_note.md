# Dataset note（合成测试材料）

本文件为本地测试而合成，数字与配置/论文节选保持一致，不代表任何真实实验记录。

- Dataset: WMT 2014 English-German
- Version: WMT 2014
- Scale: about 4.5 million sentence pairs
- Preprocessing: byte-pair encoding (BPE), shared source-target vocabulary of 37,000 tokens; sentence pairs batched by approximate sequence length.
- Splits: train = WMT 2014 English-German training set; validation = newstest2013; test = newstest2014.
- Usage: training; model selection on newstest2013; final evaluation on newstest2014.
- License: WMT 2014 shared task data license (see the workshop data page).
- Preparation command: `python prepare_data.py --dataset wmt14_en_de --out data/wmt14`

Note: the materials do not report the number of independent training repetitions.
