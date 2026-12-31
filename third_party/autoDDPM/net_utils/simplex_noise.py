# Code from https://github.com/Julian-Wyatt/AnoDDPM
#
# -------------------------------------------------------------------------------------
# MIT License
#
# Copyright (c) 2022 Julian Wyatt
#
# Permission is hereby granted, free of charge, to any person obtaining a copy
# of this software and associated documentation files (the "Software"), to deal
# in the Software without restriction, including without limitation the rights
# to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
# copies of the Software, and to permit persons to whom the Software is
# furnished to do so, subject to the following conditions:
#
# The above copyright notice and this permission notice shall be included in all
# copies or substantial portions of the Software.

# https://github.com/lmas/opensimplex fork


# CHANGED (see CHANGES.md #3): only the gaussian branch is kept, which removes the numba dependency.
import torch


def generate_noise(noise_type, x, timestep=None, generator=None):
    if noise_type == "simplex":
        assert timestep is not None
        raise NotImplementedError('simplex noise was removed in this copy; AutoDDPM uses gaussian')
    else: # gaussian
        noise = torch.randn(
            x.shape, dtype=x.dtype, layout=x.layout, generator=generator
        ).to(x.device)
    return noise
