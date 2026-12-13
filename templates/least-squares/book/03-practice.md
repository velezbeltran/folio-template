# What can the fit tell us? {#practice}

Return to the [two dependent columns](#rank-deficiency). Recall that $X$ has columns $x=(1,1,0)^\top$ and $2x$, and that $y=(1,3,4)^\top$. Try each problem before reading its solution.

## 1. Change an observation {#change-observation}

Replace the third observation by an arbitrary number $c$. Does the original fit $\hat y=(2,2,0)^\top$ remain optimal? Find the new minimum squared error.

**Solution.** The new residual is $r=(-1,1,c)^\top$. Its first two entries cancel in the inner product with $x$, and its third entry multiplies zero. Thus $X^\top r=0$ for every $c$. By the [normal equations](#normal-equations), the fit remains optimal. The minimum squared error is $\|r\|_2^2=2+c^2$, which can grow arbitrarily large while the fit stays fixed.

## 2. Predict a fourth response {#new-prediction}

A new observation has predictor row $a^\top=(a_1,a_2)$. When do all least squares solutions give the same prediction $a^\top\beta$? Test the rows $(3,6)$ and $(3,5)$.

**Solution.** Substitute the family of solutions from the previous chapter.

$$
a^\top\beta = 2a_1+t(a_2-2a_1).
$$

The prediction is independent of $t$ precisely when $a_2=2a_1$. The first row gives $6$ for every solution. The second gives $6-t$, so any real prediction is possible.

## 3. Generalize the test {#prediction-criterion}

For an arbitrary real design matrix $X$, characterize the predictor rows for which the prediction is unique. Prove both directions.

**Solution.** Any two solutions differ by a vector $v \in \ker(X)$. If $a$ is perpendicular to the kernel, their predictions differ by $a^\top v=0$. Conversely, given any $v$ in the kernel, both $\hat\beta$ and $\hat\beta+v$ are solutions. Agreement forces $a^\top v=0$. Hence the exact condition is

$$
a \in \ker(X)^\perp = \operatorname{col}(X^\top).
$$

The final equality follows because $Xv=0$ means that $v$ is perpendicular to every row of $X$.
