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

Suppose the columns of $X$ are $x$ and $2x$ for a nonzero vector $x \in \mathbb R^n$. Every fit has the form $(\beta_1+2\beta_2)x$. The two columns therefore span a line, and $X$ has rank one.

To find the kernel, set the fitted vector equal to zero. Since $x$ is nonzero, this forces $\beta_1=-2\beta_2$. Writing $t$ for the free coefficient $\beta_2$ gives

$$
\ker(X) = \{t(-2,1)^\top : t \in \mathbb R\}.
$$

Increasing the second coefficient by one and decreasing the first by two leaves every fitted value unchanged.
