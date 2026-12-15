def shell_mesh(name, patches, tolerance):
    """Triangulate k-min faces. Weld seams only within one physical shell."""
    import numpy as np
    vertices, faces, n = [], [], 0
    for wall in patches:
        ni, nj, _ = wall.shape
        ids = np.arange(n, n+ni*nj).reshape(ni, nj)
        a, b, c, d = (q.ravel() for q in (ids[:-1, :-1], ids[1:, :-1], ids[1:, 1:], ids[:-1, 1:]))
        vertices.append(wall.reshape(-1, 3))
        faces.extend((np.column_stack((a, b, c)), np.column_stack((a, c, d))))
        n += ni*nj
    vertices = np.vstack(vertices)
    if tolerance:
        from scipy.spatial import cKDTree
        pairs = cKDTree(vertices).query_pairs(tolerance, output_type="ndarray")
        parent = np.arange(n)
        np.minimum.at(parent, pairs[:, 1], pairs[:, 0])
        while np.any(parent != parent[parent]):
            parent = parent[parent]
        if np.linalg.norm(vertices-vertices[parent], axis=1).max() > tolerance:
            raise ValueError(f"{name}: ambiguous seam")
        keep, ids = np.unique(parent, return_inverse=True)
        vertices, faces = vertices[keep], ids[np.vstack(faces)]
    else:
        vertices, ids = np.unique(vertices, axis=0, return_inverse=True)
        faces = ids.ravel()[np.vstack(faces)]
    a, b, c = vertices[faces].transpose(1, 0, 2)
    normals = np.cross(b-a, c-a)
    if np.any(np.linalg.norm(normals, axis=1) <= tolerance**2):
        raise ValueError(f"{name}: degenerate wall triangle")
    # Every undirected edge must occur exactly twice in opposite directions.
    u, v = faces.ravel(), faces[:, [1, 2, 0]].ravel()
    key = np.minimum(u, v)*len(vertices) + np.maximum(u, v)
    edges, counts = np.unique(key, return_counts=True)
    if np.any(counts != 2):
        raise ValueError(f"{name}: {sum(counts == 1)} open and {sum(counts > 2)} nonmanifold wall edges")
    order = np.argsort(key).reshape(-1, 2)
    if np.any(u[order[:, 0]] != v[order[:, 1]]):
        raise ValueError(f"{name}: inconsistent wall winding")
    if name == "surface":
        from scipy.sparse import coo_matrix
        from scipy.sparse.csgraph import connected_components
        graph = coo_matrix((np.ones(len(u)), (u, v)), shape=(len(vertices),)*2)
        if connected_components(graph, directed=False, return_labels=False) != 1:
            raise ValueError("Expected a single connected surface")
    if np.einsum("ij,ij->", a-vertices[0], normals) <= 0:
        raise ValueError(f"{name}: inward wall normals")
    if len(vertices)-len(edges)+len(faces) != (0 if name in ("duct", "rotor_ring") else 2):
        raise ValueError(f"{name}: unexpected shell topology")
    return vertices, faces
