# The closest fitted vector {#projection}

## Which vectors can we fit? {#attainable-fits}

Suppose we have $n$ observations and $p$ predictors. Write $y \in \mathbb R^n$ for the observations and $X \in \mathbb R^{n \times p}$ for the design matrix. Each choice of coefficients $\beta \in \mathbb R^p$ produces a linear combination of the columns of $X$. The set of all attainable fits is therefore the column space $S = \operatorname{col}(X)$.

Least squares asks which point in $S$ lies closest to $y$ in Euclidean distance. Call that point $\hat y$ and write $r = y - \hat y$ for the residual. If $S$ is a plane in three dimensions, imagine dropping a perpendicular from $y$ to the plane.

## Why the perpendicular wins {#projection-proof}

To construct the perpendicular in any dimension, choose an orthonormal basis $q_1,\ldots,q_k$ of $S$. Keep the component of $y$ along each basis vector and add these components together.

$$
\hat y = \sum_{j=1}^k (q_j^\top y) q_j.
$$

Taking the inner product with any $q_i$ gives $q_i^\top \hat y = q_i^\top y$. Thus $r$ is perpendicular to every basis vector and hence to all of $S$. For any competing fit $z \in S$, the displacement $\hat y - z$ also lies in $S$. Pythagoras gives

$$
\|y-z\|_2^2 = \|r\|_2^2 + \|\hat y-z\|_2^2.
$$

The second term vanishes only when $z = \hat y$. This proves that the closest fitted vector exists and is unique.

## A test for optimality {#normal-equations}

We can check a proposed fit $X\beta$ without constructing a basis. Its residual must be perpendicular to every column of $X$, which gives the **normal equations**

$$
X^\top(y-X\beta)=0.
$$

The same Pythagorean argument proves sufficiency. Any coefficients that pass this test produce the unique closest fit.
