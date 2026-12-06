from rest_framework import serializers


class PlacesQuery(serializers.Serializer):
    # Counted after trimming; FR-01 starts suggesting at 3 characters.
    q = serializers.CharField(min_length=3, max_length=100)
