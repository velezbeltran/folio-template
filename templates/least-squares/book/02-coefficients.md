# Can we recover the coefficients? {#coefficients}

## All the ways to reach one point {#kernel}

The [projection argument](#projection) identifies a single fitted vector $\hat y$. To recover the coefficients, we must solve $X\beta = \hat y$. Think of each column of $X$ as a direction of travel. If two different routes can reach the same point, following one route and reversing the other takes us back to the origin.

The **kernel** of $X$ consists of exactly these round trips. In symbols, $\ker(X) = \{v \in \mathbb R^p : Xv = 0\}$. Fix any least squares solution $\hat\beta$. By linearity,

$$
X\beta = \hat y
\quad\Longleftrightarrow\quad X(\beta-\hat\beta)=0
\quad\Longleftrightarrow\quad \beta \in \hat\beta + \ker(X).
$$

The coefficients are unique precisely when the columns are linearly independent. If the kernel contains a nonzero vector, we can add any multiple of it to $\hat\beta$ without changing the fit.

## Two columns on the same line {#rank-deficiency}

Take $x=(1,1,0)^\top$, let $X$ have columns $x$ and $2x$, and set $y=(1,3,4)^\top$. The matrix has rank one even though it has two columns. Every fit lies on the line through $x$. Projecting onto this line gives

$$
\hat y = \frac{x^\top y}{x^\top x}x = 2x,
\qquad r = (-1,1,4)^\top.
$$

The fit averages the first two observations. The third observation contributes to the error, but neither predictor can change its fitted value.

Since $X\beta = (\beta_1+2\beta_2)x$, the data determine the combination $\beta_1+2\beta_2=2$. Taking $\beta_2=t$ gives the entire family of solutions

$$
\beta=(2,0)^\top + t(-2,1)^\top, \qquad t \in \mathbb R.
$$

For instance, $(2,0)^\top$ and $(0,1)^\top$ assign all the weight to different predictors. Both reproduce the same three fitted values. Will they also agree on a fourth observation?
