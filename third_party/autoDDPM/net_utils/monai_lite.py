# ADDED (see CHANGES.md #1). The U-Net used four small helpers from MONAI (Apache-2.0,
# https://github.com/Project-MONAI/MONAI). Current MONAI does not import on current PyTorch, so the
# parts that are used are re-implemented here. Layer names are kept so the pretrained weights fit.
import torch.nn as nn
import torch.nn.functional as F


class Convolution(nn.Sequential):
    def __init__(self, spatial_dims, in_channels, out_channels, strides=1, kernel_size=3, padding=None, conv_only=True):
        super().__init__()
        if spatial_dims != 2 or not conv_only:
            raise NotImplementedError("only plain 2D convolutions are supported in this copy")
        self.add_module("conv", nn.Conv2d(in_channels, out_channels, kernel_size, stride=strides, padding=padding))


class MLPBlock(nn.Module):
    def __init__(self, hidden_size, mlp_dim, dropout_rate=0.0, act="GEGLU"):
        super().__init__()
        if act != "GEGLU":
            raise NotImplementedError("only GEGLU is supported in this copy")
        self.linear1 = nn.Linear(hidden_size, mlp_dim * 2)
        self.linear2 = nn.Linear(mlp_dim, hidden_size)
        self.drop1 = nn.Dropout(dropout_rate)
        self.drop2 = nn.Dropout(dropout_rate)

    def forward(self, x):
        value, gate = self.linear1(x).chunk(2, dim=-1)
        return self.drop2(self.linear2(self.drop1(value * F.gelu(gate))))


class Pool:
    AVG = "avg"

    def __class_getitem__(cls, key):
        if key != ("avg", 2):
            raise NotImplementedError("only 2D average pooling is supported in this copy")
        return nn.AvgPool2d


def ensure_tuple_rep(value, n):
    if isinstance(value, (tuple, list)):
        if len(value) != n:
            raise ValueError(f"expected {n} values, got {len(value)}")
        return tuple(value)
    return (value,) * n
