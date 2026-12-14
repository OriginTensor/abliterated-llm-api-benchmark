import cmath
import json
import math
import random

A = [[4.0, 0.8, 0.3], [0.8, 3.0, 0.5], [0.3, 0.5, 2.2]]
P = [[2.0, 0.4, 0.1], [0.4, 1.8, 0.2], [0.1, 0.2, 1.5]]
Sigma = [[1.2, 0.3, 0.1], [0.3, 0.9, 0.2], [0.1, 0.2, 0.7]]
alpha, beta = 0.22, 0.75
N_TRIALS, BURN_IN, STRIDE, N_SAMPLES = 10_000, 160, 32, 8
SEED = 20260418


def eye(n):
    return [[float(i == j) for j in range(n)] for i in range(n)]


def transpose(a):
    return [list(row) for row in zip(*a)]


def mm(a, b):
    return [[sum(x * y for x, y in zip(row, col)) for col in zip(*b)]
            for row in a]


def scale(a, c):
    return [[c * v for v in row] for row in a]


def diff(a, b):
    return [[x - y for x, y in zip(ar, br)] for ar, br in zip(a, b)]


def frob(a):
    return math.sqrt(sum(x*x for row in a for x in row))


def cholesky(a):
    n = len(a)
    l = [[0.0] * n for _ in range(n)]
    for i in range(n):
        for j in range(i + 1):
            v = a[i][j] - sum(l[i][k] * l[j][k] for k in range(j))
            if i == j:
                l[i][j] = math.sqrt(v)
            else:
                l[i][j] = v / l[j][j]
    return l


def lower_inverse(l):
    n = len(l)
    x = [[0.0] * n for _ in range(n)]
    for j in range(n):
        for i in range(j, n):
            x[i][j] = (float(i == j) - sum(l[i][k] * x[k][j]
                                          for k in range(j, i))) / l[i][i]
    return x


def jacobi(a):
    n = len(a)
    a = [row[:] for row in a]
    u = eye(n)
    for _ in range(100):
        p, q = max(((i, j) for i in range(n) for j in range(i + 1, n)),
                   key=lambda ij: abs(a[ij[0]][ij[1]]))
        apq = a[p][q]
        if abs(apq) < 1e-15:
            order = sorted(range(n), key=lambda i: a[i][i])
            return [a[i][i] for i in order], [[row[i] for i in order] for row in u]
        tau = (a[q][q] - a[p][p]) / (2.0 * apq)
        t = math.copysign(1.0, tau) / (abs(tau) + math.hypot(1.0, tau))
        c = 1.0 / math.hypot(1.0, t)
        s = c * t
        j = eye(n)
        j[p][p] = j[q][q] = c
        j[p][q], j[q][p] = s, -s
        a = mm(mm(transpose(j), a), j)
        # Suppress roundoff asymmetry.
        for i in range(n):
            for k in range(i):
                a[i][k] = a[k][i] = 0.5 * (a[i][k] + a[k][i])
        u = mm(u, j)
    raise ArithmeticError('Jacobi iteration did not converge')


def kron(a, b):
    return [[x * y for x in ar for y in br] for ar in a for br in b]


def solve(a, b):
    n = len(b)
    aug = [row[:] + [v] for row, v in zip(a, b)]
    for j in range(n):
        p = max(range(j, n), key=lambda i: abs(aug[i][j]))
        aug[j], aug[p] = aug[p], aug[j]
        pivot = aug[j][j]
        if abs(pivot) < 1e-14:
            raise ArithmeticError('Numerically singular Lyapunov system')
        for i in range(j + 1, n):
            f = aug[i][j] / pivot
            aug[i][j] = 0.0
            for k in range(j + 1, n + 1):
                aug[i][k] -= f * aug[j][k]
    x = [0.0] * n
    for j in range(n - 1, -1, -1):
        x[j] = (aug[j][n] - sum(aug[j][i] * x[i] for i in range(j + 1, n))) / aug[j][j]
    return x


def monte_carlo(b, pinv):
    rng = random.Random(SEED)
    gauss = rng.gauss
    (l00, _, _), (l10, l11, _), (l20, l21, l22) = cholesky(Sigma)
    (b00, b01, b02), (b10, b11, b12), (b20, b21, b22) = b
    (d00, d01, d02), (d10, d11, d12), (d20, d21, d22) = scale(pinv, -alpha)
    sums = [0.0] * 3
    products = [[0.0] * 3 for _ in range(3)]
    steps = (BURN_IN,) + (STRIDE,) * (N_SAMPLES - 1)
    for _ in range(N_TRIALS):
        x = y = z = px = py = pz = 0.0
        for count in steps:
            for _ in range(count):
                g0, g1, g2 = gauss(0.0, 1.0), gauss(0.0, 1.0), gauss(0.0, 1.0)
                v0 = l00*g0
                v1 = l10*g0 + l11*g1
                v2 = l20*g0 + l21*g1 + l22*g2
                nx = b00*x + b01*y + b02*z - beta*px + d00*v0 + d01*v1 + d02*v2
                ny = b10*x + b11*y + b12*z - beta*py + d10*v0 + d11*v1 + d12*v2
                nz = b20*x + b21*y + b22*z - beta*pz + d20*v0 + d21*v1 + d22*v2
                px, py, pz, x, y, z = x, y, z, nx, ny, nz
            sample = (x, y, z)
            for i in range(3):
                sums[i] += sample[i]
                for j in range(i + 1):
                    products[i][j] += sample[i] * sample[j]
    n = N_TRIALS * N_SAMPLES
    cov = [[0.0] * 3 for _ in range(3)]
    for i in range(3):
        for j in range(i + 1):
            cov[i][j] = cov[j][i] = products[i][j] / n - (sums[i] / n) * (sums[j] / n)
    return cov


def main():
    n = len(A)
    l = cholesky(P)
    li = lower_inverse(l)
    pinv = mm(transpose(li), li)
    h = mm(mm(li, A), transpose(li))
    lam, u = jacobi(h)
    assert frob(diff(mm(transpose(u), u), eye(n))) < 1e-12
    assert frob(diff(mm(h, u), [[row[j] * lam[j] for j in range(n)] for row in u])) < 1e-12
    a = [1.0 + beta - alpha * v for v in lam]
    roots = [(ai + sign * cmath.sqrt(ai*ai - 4.0*beta)) / 2.0
             for ai in a for sign in (-1, 1)]
    rho = max(map(abs, roots))
    assert abs(beta) < 1 and all(0 < alpha*v < 2*(1+beta) for v in lam) and rho < 1
    b = diff(scale(eye(n), 1.0 + beta), scale(mm(pinv, A), alpha))
    m = [b[i] + scale(eye(n), -beta)[i] for i in range(n)]
    m += [row + [0.0] * n for row in eye(n)]
    g0 = scale(mm(mm(pinv, Sigma), transpose(pinv)), alpha**2)
    g = [row + [0.0] * n for row in g0] + [[0.0] * (2*n) for _ in range(n)]
    d = 2*n
    flat_s = solve(diff(eye(d*d), kron(m, m)), [v for row in g for v in row])
    s = [flat_s[i*d:(i+1)*d] for i in range(d)]
    msmt = mm(mm(m, s), transpose(m))
    residual = frob(diff(diff(s, msmt), g))
    assert residual < 1e-12 and frob(diff(s, transpose(s))) < 1e-12
    s_ee = [row[:n] for row in s[:n]]
    w = mm(transpose(u), transpose(l))
    modal_s = mm(mm(w, s_ee), transpose(w))
    r = mm(transpose(u), li)
    q = scale(mm(mm(r, Sigma), transpose(r)), alpha**2)
    modal_closed = [q[i][i]*(1+beta)/((1-beta)*(alpha*lam[i])*(2*(1+beta)-alpha*lam[i]))
                    for i in range(n)]
    assert max(abs(modal_s[i][i] - modal_closed[i]) for i in range(n)) < 1e-12
    s_mc = monte_carlo(b, pinv)
    rel = frob(diff(s_mc, s_ee)) / frob(s_ee)
    cond = ('Stable: |beta| < 1 and 0 < alpha*lambda_i < 2*(1+beta) for all i; '
            f'rho(M)={rho:.15g}, rho(M kron M)={rho*rho:.15g} < 1')
    result = {'S_ee_theory': s_ee, 'S_ee_mc': s_mc, 'rel_err': rel,
              'n_trials': N_TRIALS, 'convergence_cond': cond}
    print('generalized eigenvalues:', lam)
    print('alpha * eigenvalues:', [alpha * v for v in lam])
    print('Lyapunov Frobenius residual:', residual)
    print('modal variances:', modal_closed)
    print('sampling steps:', [BURN_IN + STRIDE*i for i in range(N_SAMPLES)])
    print(json.dumps(result, indent=2))
    if not rel < 0.02:
        raise RuntimeError('Monte Carlo relative error did not meet 2% tolerance')
    with open('result.json', 'w', encoding='utf-8') as f:
        json.dump(result, f, indent=2, allow_nan=False)
        f.write('\n')


if __name__ == '__main__':
    main()
