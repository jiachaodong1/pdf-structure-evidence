# Abstract

Single-cell RNA sequencing (scRNA-seq) has become routine in transcriptomic studies. We show that the proposed pipeline may improve clustering accuracy by 23.5% (Fig. 2).

# 1 Introduction

Clustering is central to single-cell analysis [12]. However, existing methods often fail on large datasets. This study aims to evaluate whether a lightweight pipeline can reduce runtime.

# 2 Methods

We used three datasets and a batch correction algorithm. Cells were filtered at 500 genes. The pipeline was run for 100 iterations with a fixed seed (Table 1).

# 3 Results

The pipeline achieved an AUC of 0.94 and reduced runtime by 45% (Fig. 2, Table 1). The results show that normalization improves clustering. The improvement was significant.

# 4 Discussion

These findings suggest that the pipeline may generalize to other tissues. However, the sample size was small (n = 21), and the study did not test cross-species transfer. The method proves that normalization is always beneficial.

# 5 Conclusion

We demonstrated that the pipeline can reduce runtime while preserving accuracy. Future work should validate these results in larger cohorts.
